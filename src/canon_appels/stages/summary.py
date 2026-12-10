"""Résumé structuré par gabarit : besoin du client, contraintes, informations manquantes,
étapes suivantes, issue de l'appel, puces.

Le résumé est construit à partir des entités normalisées, jamais à partir du texte brut :
il ne peut donc pas reprendre une donnée personnelle, ni « inventer » une valeur absente de
l'analyse. Un résumé par LLM s'ajoute en implémentant `interfaces.Summarizer` ; ce gabarit
reste son repli.
"""

from __future__ import annotations

from datetime import date

from canon_appels.domain import Domain
from canon_appels.models import NluResult, Segment, SummaryResult
from canon_appels.text import fold


def _fmt_date(value: object) -> str:
    try:
        return date.fromisoformat(str(value)).strftime("%d/%m/%Y")
    except ValueError:
        return str(value)


def _fmt_amount(value: object) -> str:
    return f"{float(value):.0f} €" if isinstance(value, (int, float)) else str(value)


class TemplateSummarizer:
    method = "template"
    engine = "summary-template-fr-1.0.0"

    def __init__(self, domain: Domain):
        self.domain = domain

    def _facts(self, nlu: NluResult) -> list[str]:
        d = self.domain
        e = nlu.entity
        facts = []
        if category := e("vehicule", "category"):
            label = d.category_labels.get(str(category.normalized_value), str(category.normalized_value))
            facts.append(label[0].lower() + label[1:] if label[1:2].islower() else label)  # « citadine », mais « SUV »
        pickup, ret = e("date", "pickup"), e("date", "return")
        if pickup and ret:
            facts.append(f"du {_fmt_date(pickup.normalized_value)} au {_fmt_date(ret.normalized_value)}")
        elif pickup:
            facts.append(f"départ le {_fmt_date(pickup.normalized_value)}")
        elif ret:
            facts.append(f"retour le {_fmt_date(ret.normalized_value)}")
        if place := e("lieu", "pickup"):
            facts.append(f"départ {d.place_labels.get(str(place.normalized_value), place.normalized_value)}")
        if place := e("lieu", "return"):
            facts.append(f"retour {d.place_labels.get(str(place.normalized_value), place.normalized_value)}")
        if quoted := e("montant", "quoted"):
            facts.append(f"montant annoncé {_fmt_amount(quoted.normalized_value)}")
        if disputed := e("montant", "disputed"):
            facts.append(f"montant contesté {_fmt_amount(disputed.normalized_value)}")
        if ref := e("reference"):
            facts.append(f"dossier {ref.normalized_value}")
        return facts

    def _outcome(self, segments: list[Segment], intent: str) -> tuple[str, bool]:
        """Issue : dernier tour de l'agent qui en exprime une ; sinon, issue par défaut de l'intention."""
        d = self.domain
        for s in reversed([s for s in segments if s.speaker == "agent"]):
            folded = fold(s.text)
            for outcome in d.outcome_priority:
                if any(p.search(folded) for p in d.outcome_cues.get(outcome, ())):
                    return outcome, True
        return d.default_outcome_for(intent), False

    def summarize(self, segments: list[Segment], nlu: NluResult, direction: str) -> SummaryResult:
        d = self.domain
        intent = nlu.primary_intent
        facts = self._facts(nlu)
        need = d.intent_labels.get(intent, intent) + (f" : {', '.join(facts)}" if facts else "")
        constraints = []
        if budget := nlu.entity("montant", "budget"):
            constraints.append(f"budget {_fmt_amount(budget.normalized_value)}")
        if passengers := nlu.entity("passagers"):
            constraints.append(f"{passengers.normalized_value} passagers")
        missing = []
        for key in d.required_information.get(intent, ()):
            type_, _, role = key.partition("/")
            if nlu.entity(type_, role or None) is None:
                missing.append(d.information_labels.get(key, key))
        outcome, explicit = self._outcome(segments, intent)
        next_steps = [d.outcome_next_step[outcome]]
        if missing and intent in d.sales_intents:
            next_steps.insert(0, "Obtenir : " + ", ".join(missing))
        bullets = [need, f"Issue : {d.outcome_labels[outcome]}"]
        if constraints:
            bullets.append("Contraintes : " + ", ".join(constraints))
        if missing:
            bullets.append("À compléter : " + ", ".join(missing))
        bullets.append(f"Prochaine étape : {next_steps[0]}")
        status = "ok" if explicit or facts else "partial"
        return SummaryResult(status, self.method, self.engine, need, constraints, missing, next_steps, outcome, bullets[:5])


def not_analyzable_summary(domain: Domain, detail: str) -> SummaryResult:
    return SummaryResult(
        status="failed",
        method="template",
        engine=TemplateSummarizer.engine,
        customer_need="Appel non analysable",
        constraints=[],
        missing_information=[],
        next_steps=["Écouter l'enregistrement ou rappeler le client"],
        call_outcome=domain.default_outcome["*"],
        bullets=[f"Appel non analysable : {detail}"],
    )
