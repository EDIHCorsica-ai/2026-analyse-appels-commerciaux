"""Journal d'audit JSONL : une ligne par événement (analyse, écriture CRM, revue humaine…),
au format de contracts/audit-event.v1.schema.json.

Le journal ne contient jamais de texte de transcription ni de donnée personnelle :
uniquement des identifiants pseudonymisés, des versions, des codes et des mesures. Il
permet de répondre, pour chaque appel, à « quel modèle, quelle version, quelle décision,
pourquoi » (traçabilité des décisions automatisées).
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

from canon_appels.config import AUDIT_EVENT_SCHEMA, PIPELINE_VERSION


class AuditLog:
    def __init__(self, directory: Path | None):
        self.directory = directory
        self._lock = threading.Lock()

    def path(self) -> Path | None:
        if self.directory is None:
            return None
        return self.directory / f"audit-{datetime.now(UTC):%Y-%m-%d}.jsonl"

    def write(self, event: str, call_id: str, **fields) -> dict:
        record = {"ts": datetime.now(UTC).isoformat(timespec="milliseconds"), "event": event, "call_id": call_id,
                  "pipeline_version": PIPELINE_VERSION, **fields}
        path = self.path()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock, path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def analysis(self, contract: dict) -> dict:
        g, v = contract["guardrails"], contract["versioning"]
        return self.write(
            "analysis",
            contract["metadata"]["call_id"],
            components=v["components"],
            processing_mode=v["processing_mode"],
            degraded_stages=v["degraded_stages"],
            latency_ms=v["latency_ms"],
            cost_eur=v["cost"]["estimated_eur"],
            primary_intent=contract["nlu"]["primary_intent"],
            priority_score=contract["scoring"]["priority_score"],
            analyzable=g["analyzable"],
            overall_confidence=g["overall_confidence"],
            low_confidence=g["low_confidence"],
            reasons=[r["code"] for r in g["low_confidence_reasons"]],
            recommended_action=g["recommended_action"],
        )

    def write_back(self, call_id: str, crm_write_back: dict) -> dict:
        return self.write(
            "write_back",
            call_id,
            decision=crm_write_back["decision"],
            status=crm_write_back["status"],
            injected_fields=crm_write_back["injected_fields"],
            withheld_fields=[w["field"] for w in crm_write_back["withheld_fields"]],
        )

    def human_review(self, call_id: str, reviewer_id: str, outcome: str, corrected_fields: list[str]) -> dict:
        return self.write("human_review", call_id, reviewer_id=reviewer_id, review_outcome=outcome,
                          corrected_fields=corrected_fields)


NULL_AUDIT = AuditLog(directory=None)


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    schema = json.loads(AUDIT_EVENT_SCHEMA.read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


def audit_errors(record: dict) -> list[str]:
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '<racine>'} : {e.message}"
            for e in _validator().iter_errors(record)]
