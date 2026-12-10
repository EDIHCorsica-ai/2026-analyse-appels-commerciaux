"""Contrats des étapes du pipeline.

Chaque étape est une classe qui expose `engine` (identifiant versionné, reporté dans
`versioning.components` du contrat de sortie) et une méthode unique. Le canon fournit une
implémentation de référence hors ligne pour chaque étape. Un moteur réel (reconnaissance
vocale, LLM, modèle de scoring appris) s'ajoute en implémentant le protocole correspondant,
puis en le passant à `Pipeline`. Le pipeline garde l'implémentation de référence comme
repli : une étape en échec est signalée dans `versioning.degraded_stages`, jamais masquée.

    ASR  →  diarisation  →  masquage PII  →  NLU  →  résumé  →  scoring  →  garde-fous  →  contrat
"""

from __future__ import annotations

from datetime import date
from typing import Protocol

from canon_appels.models import (
    AsrResult,
    CallInput,
    DiarizationResult,
    NluResult,
    ScoreResult,
    Segment,
    SummaryResult,
)


class AsrEngine(Protocol):
    """Audio (ou transcription fournie) → segments horodatés, avec une confiance par segment."""

    engine: str

    def transcribe(self, call: CallInput) -> AsrResult: ...


class Diarizer(Protocol):
    """Attribution des locuteurs : agent, client, tiers."""

    engine: str

    def diarize(self, segments: list[Segment], direction: str) -> tuple[list[Segment], DiarizationResult]: ...


class NluEngine(Protocol):
    """Segments déjà masqués → intentions, entités typées avec rôle et confiance, sentiment.

    `ref` est la date locale de l'appel : elle sert à résoudre « samedi », « le 12 juillet ».
    """

    method: str  # rules | ml | llm
    engine: str

    def analyze(self, segments: list[Segment], ref: date) -> NluResult: ...


class Summarizer(Protocol):
    """Résumé structuré : besoin, contraintes, informations manquantes, étapes suivantes, issue."""

    method: str  # template | llm
    engine: str

    def summarize(self, segments: list[Segment], nlu: NluResult, direction: str) -> SummaryResult: ...


class Scorer(Protocol):
    """Score de priorisation 0–100 expliqué par 2 à 5 facteurs signés, et prochaine action."""

    method: str  # heuristic | model
    engine: str

    def score(self, nlu: NluResult, summary: SummaryResult, call: CallInput) -> ScoreResult: ...
