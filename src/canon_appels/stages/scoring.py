"""Scoring explicable : score de priorisation 0–100 expliqué par 2 à 5 facteurs signés,
qualité du lead, probabilité de conversion, qualité de résolution, prochaine action et
statut suggéré.

Toutes les pondérations sont dans le pack métier (`scoring`, `next_best_actions`) : le
score est une somme de points lisible par un manager, chaque facteur dit ce qu'il ajoute
ou retire. Un modèle appris s'ajoute en implémentant `interfaces.Scorer`, à condition de
rester explicable (contrat : `scoring.factors`). Le statut suggéré n'est jamais appliqué
sans validation humaine, et jamais à un lead dans un statut final.
"""

from __future__ import annotations

import math
from datetime import date

from canon_appels.domain import Domain
from canon_appels.models import CallInput, NluResult, ScoreFactor, ScoreResult, SummaryResult


def _days_until(value: object, ref: date) -> int | None:
    try:
        return (date.fromisoformat(str(value)) - ref).days
    except ValueError:
        return None


class HeuristicScorer:
    method = "heuristic"
    engine = "scoring-heuristic-1.0.0"

    def __init__(self, domain: Domain):
        self.domain = domain
        self.w = domain.scoring

    def score(self, nlu: NluResult, summary: SummaryResult, call: CallInput) -> ScoreResult:
        d, w = self.domain, self.w
        sales = nlu.primary_intent in d.sales_intents
        outcome = summary.call_outcome
        missing = min(len(summary.missing_information), w["missing_information_max"])
        factors: list[ScoreFactor] = []

        def add(code: str, label: str, impact: float) -> None:
            if impact:
                factors.append(ScoreFactor(code, label, float(impact)))

        intent_label = d.intent_labels.get(nlu.primary_intent, nlu.primary_intent).lower()
        if sales:
            add("intention_commerciale", f"Intention commerciale : {intent_label}", w["sales_intent"])
        else:
            add("intention_service", f"Demande de service : {intent_label}", w["service_intent"])
        pickup = nlu.entity("date", "pickup")
        days = _days_until(pickup.normalized_value, call.started_at.date()) if pickup else None
        pickup_soon = False
        if sales and days is not None and days >= 0:
            for limit, points in w["pickup_within_days"]:
                if days <= limit:
                    add("depart_proche", f"Départ dans {days} jour(s)", points)
                    pickup_soon = True
                    break
        amount_known = bool(nlu.entity("montant", "budget") or nlu.entity("montant", "quoted"))
        if sales and amount_known:
            add("montant_connu", "Budget ou montant annoncé connu", w["amount_known"])
        if sales and outcome in w["outcome_priority"]:
            add(f"issue_{outcome}", f"Issue : {d.outcome_labels[outcome].lower()}", w["outcome_priority"][outcome])
        if sales and missing:
            add("informations_manquantes", f"{missing} information(s) à compléter", w["missing_information_each"] * missing)
        if nlu.sentiment == "negative":
            add("client_mecontent", "Client mécontent", w["negative_sentiment"])
        if call.context.previous_calls:
            add("client_deja_en_contact", f"{call.context.previous_calls} appel(s) précédent(s)", w["previous_calls"])

        base = w["base"].get(call.direction, w["base"]["inbound"])
        priority = int(round(max(0.0, min(100.0, base + sum(f.impact for f in factors)))))
        shown = sorted(factors, key=lambda f: -abs(f.impact))[:5]
        if len(shown) < 2:
            label = "Base : appel entrant" if call.direction == "inbound" else "Base : appel sortant"
            shown.append(ScoreFactor(f"base_{call.direction}", label, 0.0))
        if len(shown) < 2:
            shown.append(ScoreFactor("aucun_autre_signal", "Aucun autre signal notable", 0.0))

        c = w["conversion_logit"]
        logit = (c["intercept"] + (c["sales_intent"] if sales else c["service_intent"])
                 + (c["pickup_soon"] if pickup_soon else 0.0) + (c["amount_known"] if amount_known else 0.0)
                 + (c["negative_sentiment"] if nlu.sentiment == "negative" else 0.0)
                 + c["missing_information_each"] * missing + c["outcome"].get(outcome, 0.0))
        conversion = 1 / (1 + math.exp(-logit))

        required = d.required_information.get(nlu.primary_intent, ())
        found = len(required) - len(summary.missing_information)
        quality = 100 * (found / len(required) if required else 1.0) * (0.6 + 0.4 * amount_known) if sales else 20.0

        return ScoreResult(
            method=self.method,
            engine=self.engine,
            priority_score=priority,
            lead_quality_score=round(quality, 1),
            conversion_probability=round(conversion, 3),
            resolution_quality=w["outcome_resolution"].get(outcome, 0.5),
            factors=shown,
            next_best_action=self._next_action(nlu, summary, sales),
            suggested_status=self._status(nlu, summary, sales, call),
        )

    def _next_action(self, nlu: NluResult, summary: SummaryResult, sales: bool) -> dict:
        nba = self.domain.next_best_actions
        if nlu.sentiment == "negative" and not sales:
            return dict(nba["negative_service"])
        closed = self.w["status_by_outcome"].get(summary.call_outcome) in self.domain.final_statuses
        if sales and summary.missing_information and not closed:
            action = dict(nba["missing_information"])
            action["label"] = action["label"].format(missing=", ".join(summary.missing_information))
            return action
        return dict(nba["by_outcome"][summary.call_outcome])

    def _status(self, nlu: NluResult, summary: SummaryResult, sales: bool, call: CallInput) -> str | None:
        if not sales or call.context.lead_status in self.domain.final_statuses:
            return None
        status = self.w["status_by_outcome"].get(summary.call_outcome)
        if status is None and nlu.entity("date", "pickup") and not summary.missing_information:
            status = self.w["qualified_status"]
        return status
