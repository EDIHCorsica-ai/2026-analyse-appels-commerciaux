"""Chargement d'un corpus annoté (JSONL).

Le même format sert au corpus synthétique et à la vérité terrain issue de la labellisation
d'appels réels pseudonymisés (voir docs/evaluation.md) : l'évaluation ne change pas, seule
la source des appels change. Les identifiants sont pseudonymisés dès le chargement.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from canon_appels.config import SYNTHETIC_CORPUS
from canon_appels.models import CallContext, CallInput, Segment
from canon_appels.pii import pseudonymize


@dataclass
class GoldCall:
    """Un appel et sa vérité terrain."""

    call: CallInput
    primary_intent: str
    intents: list[str]
    entities: list[dict]  # {type, role, normalized}
    outcome: str | None
    sentiment: str | None
    expert_scores: list[float]
    converted: bool | None
    analyzable: bool
    difficulty: str
    agent_notes: str

    @property
    def call_id(self) -> str:
        return self.call.call_id


def load_corpus(path: Path = SYNTHETIC_CORPUS) -> list[GoldCall]:
    calls = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        labels = rec["labels"]
        started = datetime.fromisoformat(rec["started_at"])
        segments = [Segment(i, int(s["start_ms"]), int(s["end_ms"]), s.get("speaker", "unknown"), s["text"],
                            float(s.get("confidence", 0.98)))
                    for i, s in enumerate(rec["segments"])]
        ctx = rec.get("context") or {}
        call = CallInput(
            call_id=pseudonymize("call", rec["call_id"]),
            lead_id=pseudonymize("lead", rec["customer_key"]),
            agent_id=pseudonymize("agent", rec["agent_key"]),
            started_at=started,
            ended_at=started + timedelta(seconds=rec["duration_seconds"]),
            duration_seconds=rec["duration_seconds"],
            direction=rec["direction"],
            source=rec.get("source", "synthetic"),
            segments=segments,
            context=CallContext(lead_status=ctx.get("lead_status"), previous_calls=int(ctx.get("previous_calls") or 0)),
        )
        calls.append(GoldCall(
            call=call,
            primary_intent=labels["primary_intent"],
            intents=labels.get("intents", [labels["primary_intent"]]),
            entities=labels.get("entities", []),
            outcome=labels.get("outcome"),
            sentiment=labels.get("sentiment"),
            expert_scores=labels.get("expert_scores", []),
            converted=labels.get("converted"),
            analyzable=rec.get("result", "answered") == "answered",
            difficulty=labels.get("difficulty", "standard"),
            agent_notes=rec.get("agent_notes", ""),
        ))
    return calls
