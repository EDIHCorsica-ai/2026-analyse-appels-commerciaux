"""Contrat de sortie IA (contracts/call-analysis.v1.schema.json) : construction et validation.

Deux niveaux de validation : le schéma JSON (structure, types, bornes, invariants comme
`pii_masked = true`), puis le vocabulaire du pack métier (intentions, types et rôles
d'entités, issues, actions, statuts). Un contrat invalide est un bug du pipeline : il
n'est jamais transmis au CRM.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from functools import lru_cache

from jsonschema import Draft202012Validator

from canon_appels.config import CALL_ANALYSIS_SCHEMA, LANGUAGE, PII_VERSION, PIPELINE_VERSION, RULES_VERSION
from canon_appels.domain import Domain
from canon_appels.models import (
    AsrResult,
    CallInput,
    DiarizationResult,
    NluResult,
    ScoreResult,
    Segment,
    SummaryResult,
)

SCHEMA_VERSION = "1.0.0"
STAGES = ("asr", "diarization", "nlu", "summary", "scoring", "writeback")


@lru_cache(maxsize=1)
def validator() -> Draft202012Validator:
    schema = json.loads(CALL_ANALYSIS_SCHEMA.read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


def schema_errors(contract: dict) -> list[str]:
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '<racine>'} : {e.message}"
            for e in validator().iter_errors(contract)]


def domain_errors(contract: dict, domain: Domain) -> list[str]:
    errors = []
    nlu = contract.get("nlu", {})
    for label in [nlu.get("primary_intent")] + [i.get("label") for i in nlu.get("intents", [])]:
        if label not in domain.intents:
            errors.append(f"nlu : intention inconnue du pack métier « {label} »")
    for e in nlu.get("entities", []):
        if e["type"] not in domain.entity_types:
            errors.append(f"nlu/entities : type inconnu « {e['type']} »")
        elif e["role"] not in domain.roles(e["type"]):
            errors.append(f"nlu/entities : rôle « {e['role']} » non prévu pour {e['type']}")
        elif e["critical"] != (e["type"] in domain.critical_types):
            errors.append(f"nlu/entities : criticité incohérente pour {e['type']}")
    if contract.get("summary", {}).get("call_outcome") not in domain.outcomes:
        errors.append(f"summary : issue inconnue « {contract.get('summary', {}).get('call_outcome')} »")
    scoring = contract.get("scoring", {})
    if scoring.get("next_best_action", {}).get("type") not in domain.next_best_actions["types"]:
        errors.append("scoring : type d'action inconnu")
    if scoring.get("suggested_status") not in (None, *domain.lead_statuses):
        errors.append(f"scoring : statut inconnu « {scoring.get('suggested_status')} »")
    return errors


def validation_errors(contract: dict, domain: Domain) -> list[str]:
    return schema_errors(contract) + domain_errors(contract, domain)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.isoformat(timespec="seconds")


def _segment(s: Segment) -> dict:
    return {
        "index": s.index,
        "start_ms": max(0, int(s.start_ms)),
        "end_ms": max(0, int(s.end_ms)),
        "speaker": s.speaker if s.speaker in ("agent", "client", "third_party") else "unknown",
        "text": s.text,
        "confidence": round(max(0.0, min(1.0, s.confidence)), 3),
    }


def build_contract(
    *,
    call: CallInput,
    domain: Domain,
    asr: AsrResult,
    diarization: DiarizationResult,
    segments: list[Segment],
    pii_counts: dict[str, int],
    turns: dict[str, list[dict]],
    nlu: NluResult,
    summary: SummaryResult,
    scoring: ScoreResult,
    guardrails: dict,
    latency_ms: dict[str, int],
    degraded: list[str],
    processing_mode: str,
    cost: dict,
    crm_write_back: dict,
) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "metadata": {
            "call_id": call.call_id,
            "lead_id": call.lead_id,
            "agent_id": call.agent_id,
            "direction": call.direction,
            "channel": call.channel if call.channel in ("phone", "mobile_app", "voip", "other") else "other",
            "language": LANGUAGE,
            "started_at": iso(call.started_at),
            "ended_at": iso(call.ended_at),
            "duration_seconds": max(0, int(call.duration_seconds)),
            "analyzed_at": iso(datetime.now(UTC)),
            "source": call.source if call.source in ("telephony", "upload", "synthetic", "manual") else "manual",
        },
        "transcription": {
            "status": asr.status,
            "raw_text": " ".join(s.text for s in segments),
            "segments": [_segment(s) for s in segments],
            "asr_confidence": round(asr.asr_confidence, 3),
            "word_error_rate_estimated": asr.wer_estimated,
            "pii_masked": True,
            "pii_masked_counts": pii_counts,
            "diarization": {
                "status": diarization.status,
                "method": diarization.method,
                "speakers_detected": diarization.speakers_detected,
                "confidence": diarization.confidence,
                **turns,
            },
        },
        "nlu": {
            "status": nlu.status,
            "method": nlu.method,
            "primary_intent": nlu.primary_intent,
            "confidence": round(nlu.confidence, 3),
            "intents": [{"label": label, "confidence": round(conf, 3)} for label, conf in nlu.intents],
            "entities": [] if nlu.status == "failed" else [
                {
                    "type": e.type,
                    "role": e.role,
                    "raw_value": e.raw_value,
                    "normalized_value": e.normalized_value,
                    "confidence": round(e.confidence, 3),
                    "critical": e.critical,
                    "segment_index": e.segment_index,
                }
                for e in nlu.entities
            ],
            "sentiment": nlu.sentiment,
            "sentiment_confidence": round(nlu.sentiment_confidence, 3),
        },
        "summary": {
            "status": summary.status,
            "method": summary.method,
            "customer_need": summary.customer_need,
            "constraints": summary.constraints,
            "missing_information": summary.missing_information,
            "next_steps": summary.next_steps,
            "call_outcome": summary.call_outcome,
            "bullets": summary.bullets[:5] or ["Résumé indisponible."],
        },
        "scoring": {
            "method": scoring.method,
            "priority_score": scoring.priority_score,
            "lead_quality_score": scoring.lead_quality_score,
            "conversion_probability": scoring.conversion_probability,
            "resolution_quality": scoring.resolution_quality,
            "factors": [{"code": f.code, "label": f.label, "impact": round(f.impact, 1)} for f in scoring.factors],
            "next_best_action": scoring.next_best_action,
            "suggested_status": scoring.suggested_status,
        },
        "guardrails": guardrails,
        "versioning": {
            "pipeline_version": PIPELINE_VERSION,
            "components": {
                "asr": asr.engine,
                "diarization": diarization.engine,
                "nlu": nlu.engine,
                "summary": summary.engine,
                "scoring": scoring.engine,
                "prompts": "n/a",  # aucun LLM dans le profil de référence
                "rules": RULES_VERSION,
                "pii_masking": PII_VERSION,
                "domain": domain.version,
            },
            "processing_mode": processing_mode,
            "degraded": bool(degraded),
            "degraded_stages": [s for s in STAGES if s in degraded],
            "latency_ms": latency_ms,
            "processing_latency_ms": latency_ms["total"],
            "cost": cost,
            "llm_usage": None,
        },
        "crm_write_back": crm_write_back,
    }
