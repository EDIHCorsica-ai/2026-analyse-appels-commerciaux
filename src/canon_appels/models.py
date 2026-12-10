"""Objets échangés entre les étapes du pipeline (les contrats d'étape sont dans interfaces.py)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from canon_appels.config import DEFAULT_THRESHOLDS, Thresholds

SPEAKERS = ("agent", "client", "third_party", "unknown")


@dataclass
class Segment:
    index: int
    start_ms: int
    end_ms: int
    speaker: str
    text: str
    confidence: float = 1.0


@dataclass
class AsrResult:
    segments: list[Segment]
    status: str  # ok | partial | failed
    engine: str
    asr_confidence: float
    wer_estimated: float | None
    audio_seconds: float
    speakers_assigned: bool  # le moteur a déjà attribué les locuteurs (canaux séparés, transcript fourni)
    error: str | None = None


@dataclass
class DiarizationResult:
    status: str  # ok | skipped | failed
    method: str  # reference | heuristic | none
    engine: str
    confidence: float | None
    speakers_detected: int


@dataclass
class Entity:
    type: str
    role: str | None
    raw_value: str
    normalized_value: str | int | float | bool | None
    confidence: float
    critical: bool
    segment_index: int | None = None


@dataclass
class NluResult:
    status: str  # ok | degraded | failed
    method: str  # rules | ml | llm
    engine: str
    primary_intent: str
    confidence: float
    intents: list[tuple[str, float]]
    entities: list[Entity]
    sentiment: str  # positive | neutral | negative
    sentiment_confidence: float
    conflicts: list[str] = field(default_factory=list)  # « type:rôle » à valeurs contradictoires

    def entity(self, type_: str, role: str | None = None) -> Entity | None:
        candidates = [e for e in self.entities if e.type == type_ and (role is None or e.role == role)]
        return max(candidates, key=lambda e: e.confidence, default=None)


@dataclass
class SummaryResult:
    status: str  # ok | partial | failed
    method: str  # template | llm
    engine: str
    customer_need: str
    constraints: list[str]
    missing_information: list[str]
    next_steps: list[str]
    call_outcome: str
    bullets: list[str]


@dataclass
class ScoreFactor:
    code: str
    label: str
    impact: float  # points ajoutés (ou retirés) au score de priorisation


@dataclass
class ScoreResult:
    method: str  # heuristic | model
    engine: str
    priority_score: int
    lead_quality_score: float
    conversion_probability: float
    resolution_quality: float
    factors: list[ScoreFactor]
    next_best_action: dict
    suggested_status: str | None


@dataclass
class CallContext:
    """Contexte CRM transmis avec l'appel (aucune donnée personnelle)."""

    lead_status: str | None = None
    previous_calls: int = 0


@dataclass
class CallInput:
    call_id: str  # identifiants déjà pseudonymisés
    started_at: datetime
    duration_seconds: int
    direction: str = "inbound"
    channel: str = "phone"
    source: str = "synthetic"
    lead_id: str | None = None
    agent_id: str | None = None
    ended_at: datetime | None = None
    segments: list[Segment] | None = None  # transcription fournie ; sinon un moteur ASR traite l'audio
    context: CallContext = field(default_factory=CallContext)
    thresholds: Thresholds = DEFAULT_THRESHOLDS
