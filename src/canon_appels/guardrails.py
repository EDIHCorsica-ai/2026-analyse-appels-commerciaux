"""Incertitude et garde-fous : appel analysable ou non, confiance globale, raisons de faible
confiance codifiées, action recommandée.

Règle de base : aucun résultat n'est inventé. Un appel non analysable produit quand même
un contrat valide (analyzable = false, aucune entité, action discard ou reprocess). Toute
faible confiance est signalée avec au moins une raison et une action recommandée.
"""

from __future__ import annotations

from dataclasses import dataclass

from canon_appels.config import HIGH_WER, MAX_ANALYZABLE_WER, MIN_ANALYZABLE_SECONDS, MIN_ANALYZABLE_WORDS, Thresholds
from canon_appels.domain import Domain
from canon_appels.models import AsrResult, DiarizationResult, NluResult, SummaryResult
from canon_appels.text import word_count

# Raisons qui, à elles seules, mettent l'appel entier en faible confiance.
BLOCKING_REASONS = frozenset(
    {"not_analyzable", "audio_too_short", "high_estimated_wer", "critical_entity_conflict", "diarization_failed"}
)
# Pondération de la confiance globale (somme = 1) et pénalité par étape dégradée.
WEIGHTS = {"asr": 0.4, "diarization": 0.1, "nlu": 0.35, "summary": 0.15}
DEGRADED_FACTOR = 0.92


@dataclass
class Analyzability:
    analyzable: bool
    code: str | None = None  # audio_too_short | high_estimated_wer | not_analyzable
    detail: str = ""


def check_analyzable(asr: AsrResult, duration_seconds: int) -> Analyzability:
    words = sum(word_count(s.text) for s in asr.segments)
    if asr.status == "failed" or not asr.segments:
        return Analyzability(False, "not_analyzable", asr.error or "aucune transcription exploitable")
    if words < MIN_ANALYZABLE_WORDS or max(duration_seconds, asr.audio_seconds) < MIN_ANALYZABLE_SECONDS:
        return Analyzability(False, "audio_too_short", f"{words} mots reconnus")
    if asr.wer_estimated is not None and asr.wer_estimated > MAX_ANALYZABLE_WER:
        return Analyzability(False, "high_estimated_wer", f"WER estimé {asr.wer_estimated:.0%} > {MAX_ANALYZABLE_WER:.0%}")
    return Analyzability(True)


def not_analyzable(asr: AsrResult, analyzability: Analyzability, thresholds: Thresholds) -> dict:
    reasons = [{"code": analyzability.code or "not_analyzable", "detail": analyzability.detail}]
    if analyzability.code != "not_analyzable":
        reasons.append({"code": "not_analyzable", "detail": "appel non exploitable : aucun champ n'est déduit"})
    return {
        "analyzable": False,
        "overall_confidence": round(min(asr.asr_confidence, 0.3), 3),
        "low_confidence": True,
        "low_confidence_reasons": reasons,
        "recommended_action": "reprocess" if analyzability.code == "high_estimated_wer" else "discard",
        "critical_entities": {"count": 0, "min_confidence": None, "all_above_threshold": False},
        "thresholds": {"overall": thresholds.overall, "critical_entity": thresholds.critical_entity},
    }


def evaluate(asr: AsrResult, diarization: DiarizationResult, nlu: NluResult, summary: SummaryResult,
             degraded: list[str], thresholds: Thresholds, domain: Domain) -> dict:
    critical = [e for e in nlu.entities if e.type in domain.critical_types]
    reasons: list[dict] = []

    def reason(code: str, detail: str) -> None:
        reasons.append({"code": code, "detail": detail})

    diar_conf = diarization.confidence if diarization.status == "ok" and diarization.confidence is not None else 0.4
    summary_conf = {"ok": 1.0, "partial": 0.6}.get(summary.status, 0.0)
    overall = (WEIGHTS["asr"] * asr.asr_confidence + WEIGHTS["diarization"] * diar_conf
               + WEIGHTS["nlu"] * nlu.confidence + WEIGHTS["summary"] * summary_conf)
    overall *= DEGRADED_FACTOR ** len(degraded)

    if asr.asr_confidence < 0.7:
        reason("asr_low_confidence", f"confiance ASR {asr.asr_confidence:.2f} < 0.70")
    if asr.wer_estimated is not None and asr.wer_estimated > HIGH_WER:
        reason("high_estimated_wer", f"WER estimé {asr.wer_estimated:.0%} > {HIGH_WER:.0%}")
    if diarization.status == "failed":
        reason("diarization_failed", "rôles agent / client non identifiés")
    second = nlu.intents[1][1] if len(nlu.intents) > 1 else 0.0
    if nlu.confidence < 0.5 or (nlu.confidence < 0.65 and nlu.confidence - second < 0.1):
        reason("intent_ambiguous", f"intention {nlu.primary_intent} à {nlu.confidence:.2f}")
    low_entities = [e for e in critical if e.confidence < thresholds.critical_entity]
    if low_entities:
        overall -= 0.03
        kinds = ", ".join(sorted({f"{e.type}/{e.role or '-'}" for e in low_entities}))
        reason("critical_entity_low_confidence", f"{kinds} sous le seuil {thresholds.critical_entity:.2f}")
    conflicts = [c for c in nlu.conflicts if c.split(":")[0] in domain.critical_types]
    if conflicts:
        overall -= 0.05
        reason("critical_entity_conflict", "valeurs contradictoires : " + ", ".join(conflicts))
    if summary.status != "ok":
        reason("summary_incomplete", f"résumé {summary.status}")
    if degraded:
        reason("stage_degraded", "mode dégradé : " + ", ".join(degraded))

    overall = round(max(0.0, min(1.0, overall)), 3)
    if overall < thresholds.overall:
        components = {"transcription": asr.asr_confidence, "compréhension": nlu.confidence, "résumé": summary_conf,
                      "étapes dégradées": DEGRADED_FACTOR ** len(degraded)}
        weakest = min(components, key=components.get)
        reason("overall_below_threshold",
               f"confiance globale {overall:.2f} < seuil {thresholds.overall:.2f} (point faible : {weakest})")
    low = overall < thresholds.overall or any(r["code"] in BLOCKING_REASONS for r in reasons)
    crit_min = min((e.confidence for e in critical), default=None)
    return {
        "analyzable": True,
        "overall_confidence": overall,
        "low_confidence": low,
        "low_confidence_reasons": _dedupe(reasons),
        "recommended_action": "human_review" if low else "auto_write",
        "critical_entities": {
            "count": len(critical),
            "min_confidence": round(crit_min, 3) if crit_min is not None else None,
            "all_above_threshold": all(e.confidence >= thresholds.critical_entity for e in critical),
        },
        "thresholds": {"overall": thresholds.overall, "critical_entity": thresholds.critical_entity},
    }


def _dedupe(reasons: list[dict]) -> list[dict]:
    seen: dict[str, dict] = {}
    for r in reasons:
        if r["code"] in seen:
            if r["detail"] not in seen[r["code"]]["detail"]:
                seen[r["code"]]["detail"] += f" ; {r['detail']}"
        else:
            seen[r["code"]] = dict(r)
    return list(seen.values())


def pending_decision(recommended_action: str) -> str:
    """Décision provisoire : le CRM, seule autorité, la confirme champ par champ (writeback.py)."""
    return {"auto_write": "write", "human_review": "attach_only"}.get(recommended_action, "none")
