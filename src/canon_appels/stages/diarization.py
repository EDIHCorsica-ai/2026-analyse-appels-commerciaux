"""Diarisation de référence : locuteurs fournis, ou heuristique d'alternance corrigée par
des indices de formulation (« à l'appareil », « je vous propose » → agent).

Un vrai moteur (séparation des canaux stéréo de la téléphonie, modèle de diarisation)
implémente `interfaces.Diarizer`. Quand les locuteurs ne sont pas identifiables, l'étape
est en échec : les garde-fous l'imposent en validation humaine.
"""

from __future__ import annotations

import re

from canon_appels.models import DiarizationResult, Segment
from canon_appels.text import fold

AGENT_CUES = ("a l appareil", "que puis je", "je vous propose", "je peux vous proposer", "je vous envoie",
              "je vous rappelle", "votre reservation", "je vous confirme")
CLIENT_CUES = ("je voudrais", "je cherche", "j ai un probleme", "on m a", "je souhaiterais", "est ce que vous")


def _cue(text: str) -> str | None:
    folded = fold(text)
    agent = sum(bool(re.search(rf"(?<![a-z]){c}(?![a-z])", folded)) for c in AGENT_CUES)
    client = sum(bool(re.search(rf"(?<![a-z]){c}(?![a-z])", folded)) for c in CLIENT_CUES)
    if agent > client:
        return "agent"
    if client > agent:
        return "client"
    return None


class ReferenceOrHeuristicDiarizer:
    engine = "diarization-reference-heuristic-1.0.0"

    def diarize(self, segments: list[Segment], direction: str) -> tuple[list[Segment], DiarizationResult]:
        if not segments:
            return [], DiarizationResult("skipped", "none", self.engine, None, 0)
        if all(s.speaker in ("agent", "client", "third_party") for s in segments):
            speakers = len({s.speaker for s in segments})
            return segments, DiarizationResult("ok", "reference", self.engine, 0.99, speakers)
        # L'agent ouvre l'appel (accueil en entrant, présentation en sortant), puis alternance.
        out = []
        for s in segments:
            guess = "agent" if s.index % 2 == 0 else "client"
            out.append(Segment(s.index, s.start_ms, s.end_ms, _cue(s.text) or guess, s.text, s.confidence))
        speakers = len({s.speaker for s in out})
        if speakers < 2:
            return out, DiarizationResult("failed", "heuristic", self.engine, 0.3, speakers)
        return out, DiarizationResult("ok", "heuristic", self.engine, 0.7, speakers)


def build_turns(segments: list[Segment]) -> dict[str, list[dict]]:
    """Tours de parole par rôle, au format du contrat (secondes)."""
    turns: dict[str, list[dict]] = {"client_turns": [], "operator_turns": [], "third_party_turns": []}
    key = {"client": "client_turns", "agent": "operator_turns", "third_party": "third_party_turns"}
    for s in segments:
        if s.speaker in key:
            turns[key[s.speaker]].append({"start_sec": round(s.start_ms / 1000, 2), "end_sec": round(s.end_ms / 1000, 2),
                                          "text": s.text})
    return turns
