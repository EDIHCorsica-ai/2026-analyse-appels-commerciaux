"""Write-back CRM contrôlé : ce que l'analyse IA peut écrire, champ par champ.

Le CRM reste l'autorité : il revalide le contrat et applique ces règles. Ce module en est
l'implémentation de référence, indépendante de tout CRM :
- appel non analysable (ou sans lead) → aucune écriture (`none`), analyse conservée ;
- faible confiance ou revue recommandée → `attach_only` : analyse jointe, champs IA
  informatifs marqués « à valider », aucun champ de la demande modifié ;
- sinon `write` : un champ n'est écrit que si son entité atteint le seuil (renforcé pour
  les types critiques), si la valeur est normalisable et cohérente, et si elle ne
  contredit pas une valeur saisie par un utilisateur ou importée.
Jamais d'écriture silencieuse : chaque champ retenu l'est avec sa raison. Le statut d'un
lead n'est jamais modifié par l'IA : il est seulement suggéré.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from canon_appels.config import Thresholds
from canon_appels.contract import iso
from canon_appels.domain import CrmField, Domain

INFORMATIONAL_FIELDS = ("ai_summary", "ai_primary_intent", "ai_sentiment", "ai_priority_score", "ai_score_factors",
                        "ai_next_best_action", "ai_suggested_status")
HUMAN_ORIGINS = {"user": "saisie par un utilisateur", "import": "importée"}


@dataclass
class CrmRecord:
    """État actuel du lead dans le CRM : valeurs par champ et provenance de chaque valeur."""

    values: dict[str, object] = field(default_factory=dict)
    provenance: dict[str, str] = field(default_factory=dict)  # champ → user | import | ai | system


@dataclass
class WriteBackPlan:
    decision: str  # write | attach_only | none
    inject: dict[str, object]  # champs de la demande à écrire
    injected_fields: list[str]
    withheld: list[dict]  # {field, reason}
    proposed: dict[str, object]  # toutes les valeurs proposées par l'IA (pour la revue humaine)
    review_required: bool
    justification: str

    def to_contract(self, status: str = "success", record_id: str | None = None, written_at: datetime | None = None) -> dict:
        return {
            "status": status,
            "decision": self.decision,
            "injected_fields": self.injected_fields,
            "withheld_fields": self.withheld,
            "justification": self.justification,
            "crm_record_id": record_id,
            "written_at": iso(written_at),
        }


@dataclass
class _Candidate:
    field: CrmField
    value: object
    confidence: float
    reason: str | None = None


def _normalize(f: CrmField, value: object, domain: Domain) -> object | None:
    if f.entity == "date":
        try:
            return date.fromisoformat(str(value)[:10]).isoformat()
        except ValueError:
            return None
    if f.entity == "lieu":
        return str(value).upper() if str(value).upper() in domain.place_labels else None
    if f.entity == "montant":
        n = value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        return round(float(n), 2) if n is not None and 0 < n < 100_000 else None
    if f.entity == "vehicule":
        return value if value in domain.categories else None
    if f.entity == "passagers":
        return value if isinstance(value, int) and 1 <= value <= 9 else None
    return str(value).strip()[:40] or None


def _none(justification: str) -> WriteBackPlan:
    return WriteBackPlan("none", {}, [], [], {}, False, justification)


def plan_write_back(contract: dict, record: CrmRecord | None, domain: Domain, thresholds: Thresholds) -> WriteBackPlan:
    g = contract["guardrails"]
    if record is None:
        return _none("Aucun lead associé à l'appel : analyse conservée sans écriture.")
    if not g["analyzable"]:
        details = " ; ".join(r["detail"] for r in g["low_confidence_reasons"])
        return _none(f"Appel non analysable ({details}) : aucune écriture.")

    candidates: list[_Candidate] = []
    for f in domain.crm_fields:
        matching = [e for e in contract["nlu"]["entities"] if e["type"] == f.entity and e["role"] == f.role]
        normalized = sorted(((e, _normalize(f, e["normalized_value"], domain)) for e in matching),
                            key=lambda pair: -pair[0]["confidence"])
        normalized = [(e, v) for e, v in normalized if v is not None]
        if matching and not normalized:
            candidates.append(_Candidate(f, None, 0.0, "valeur non normalisable"))
        if not normalized:
            continue
        best, value = normalized[0]
        minimum = thresholds.critical_entity if f.critical else thresholds.field
        contradicting = any(v != value and e["confidence"] >= minimum for e, v in normalized[1:])
        candidates.append(_Candidate(f, value, best["confidence"], "valeurs contradictoires dans l'appel" if contradicting else None))
    proposed = {c.field.field: c.value for c in candidates if c.value is not None}

    review = []
    if g["low_confidence"]:
        review.append("analyse en faible confiance")
    if g["overall_confidence"] < thresholds.overall:
        review.append(f"confiance globale {g['overall_confidence']:.2f} < seuil {thresholds.overall:.2f}")
    if g["recommended_action"] in ("human_review", "reprocess"):
        review.append(f"action recommandée par le pipeline : {g['recommended_action']}")
    if review:
        withheld = [{"field": c.field.field, "reason": f"validation humaine requise ({review[0]})"} for c in candidates]
        return WriteBackPlan("attach_only", {}, list(INFORMATIONAL_FIELDS), withheld, proposed, True,
                             f"Analyse jointe sans modification des champs de la demande : {' ; '.join(review)}.")

    call_day = date.fromisoformat(contract["metadata"]["started_at"][:10])
    start_fields = {a for a, _ in domain.date_order}
    inject: dict[str, object] = {}
    withheld: list[dict] = []
    critical_withheld = False
    for c in candidates:
        minimum = thresholds.critical_entity if c.field.critical else thresholds.field
        reason = c.reason
        if reason is None and c.confidence < minimum:
            reason = f"confiance {c.confidence:.2f} < seuil {minimum:.2f}"
        current = record.values.get(c.field.field)
        origin = record.provenance.get(c.field.field)
        if reason is None and current is not None and current != c.value and origin in HUMAN_ORIGINS:
            reason = f"conflit avec une valeur {HUMAN_ORIGINS[origin]}"
        if reason is None and c.field.field in start_fields and str(c.value) < (call_day - timedelta(days=1)).isoformat():
            reason = "date de début antérieure à l'appel"
        if reason:
            withheld.append({"field": c.field.field, "reason": reason})
            critical_withheld = critical_withheld or c.field.critical
            continue
        if current != c.value:
            inject[c.field.field] = c.value

    # Cohérence des dates après écriture : fin >= début.
    for start_field, end_field in domain.date_order:
        start = inject.get(start_field, record.values.get(start_field))
        end = inject.get(end_field, record.values.get(end_field))
        if start and end and str(end) < str(start):
            for key in (start_field, end_field):
                if inject.pop(key, None) is not None:
                    withheld.append({"field": key, "reason": "date de fin antérieure à la date de début"})
                    critical_withheld = True

    written = [f.field for f in domain.crm_fields if f.field in inject]
    confidence = f"confiance {g['overall_confidence']:.2f}"
    return WriteBackPlan(
        decision="write",
        inject=inject,
        injected_fields=list(INFORMATIONAL_FIELDS) + written,
        withheld=withheld,
        proposed=proposed,
        review_required=critical_withheld,
        justification=(f"Write-back appliqué ({confidence}) ; {len(withheld)} champ(s) retenu(s) pour validation."
                       if withheld else f"Write-back appliqué ({confidence})."),
    )
