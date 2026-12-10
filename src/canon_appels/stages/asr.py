"""ASR de référence : transcription fournie, avec simulation d'erreurs de reconnaissance.

Le canon ne contient pas de moteur de reconnaissance vocale : il lit les transcriptions
fournies (corpus synthétique, ou transcripts exportés par un opérateur téléphonique). Un
moteur réel implémente `interfaces.AsrEngine` (voir docs/architecture.md).

La simulation de bruit dégrade une transcription jusqu'à un taux d'erreur (WER) cible :
substitutions (dont chiffres et mots de nombres, qui produisent les erreurs critiques les
plus coûteuses), suppressions, insertions d'hésitations. La confiance de chaque segment
baisse avec ses erreurs, imparfaitement, comme celle d'un vrai moteur.
"""

from __future__ import annotations

import random
import re
import zlib

from canon_appels.evaluation.metrics import corpus_wer
from canon_appels.models import AsrResult, CallInput, Segment
from canon_appels.text import word_count

CLEAN_CONFIDENCE = 0.98
# Confusions phonétiques plausibles en français (dans les deux sens).
CONFUSIONS = {
    "treize": "seize", "seize": "treize", "quinze": "seize", "douze": "deux", "cent": "sans", "vingt": "vin",
    "trente": "trois", "quarante": "quatre", "juin": "juillet", "juillet": "juin", "mai": "mais", "mars": "mai",
    "gare": "car", "port": "porte", "aéroport": "après", "budget": "bouger", "jusqu'au": "jusqu'à",
}
FILLERS = ("euh", "heu", "hein", "bon")
_WORD_RE = re.compile(r"^(\W*)(.*?)(\W*)$")


def _substitute(word: str, rng: random.Random) -> str:
    prefix, core, suffix = _WORD_RE.match(word).groups()
    lower = core.lower()
    if lower in CONFUSIONS:
        core = CONFUSIONS[lower]
    elif any(ch.isdigit() for ch in core):
        digits = [i for i, ch in enumerate(core) if ch.isdigit()]
        i = rng.choice(digits)
        core = core[:i] + str((int(core[i]) + rng.randint(1, 9)) % 10) + core[i + 1 :]
    elif len(core) > 3:
        i = rng.randrange(1, len(core) - 1)
        core = core[:i] + core[i + 1 :]  # lettre avalée
    else:
        core = rng.choice(FILLERS)
    return prefix + core + suffix


def simulate_noise(segments: list[Segment], target_wer: float, seed: int = 0) -> list[Segment]:
    rng = random.Random(seed)
    out: list[Segment] = []
    for s in segments:
        words = s.text.split()
        noisy: list[str] = []
        errors = 0
        for w in words:
            if rng.random() >= target_wer:
                noisy.append(w)
                continue
            errors += 1
            kind = rng.random()
            if kind < 0.6:
                noisy.append(_substitute(w, rng))
            elif kind < 0.85:
                continue  # mot non reconnu
            else:
                noisy.extend([w, rng.choice(FILLERS)])
        rate = errors / max(1, len(words))
        confidence = CLEAN_CONFIDENCE - 1.4 * rate + rng.gauss(0, 0.04)
        out.append(Segment(s.index, s.start_ms, s.end_ms, s.speaker, " ".join(noisy), round(max(0.2, min(0.99, confidence)), 3)))
    return out


class ReferenceTranscriptAsr:
    """Utilise la transcription fournie avec l'appel ; `noise_wer` simule un ASR imparfait."""

    def __init__(self, noise_wer: float | None = None, seed: int = 0):
        self.noise_wer = noise_wer or None
        self.seed = seed
        self.engine = "reference-transcript-1.0.0" + (f"+noise-{self.noise_wer:.2f}" if self.noise_wer else "")

    def transcribe(self, call: CallInput) -> AsrResult:
        if not call.segments:
            return AsrResult([], "failed", self.engine, 0.0, None, 0.0, False,
                             error="aucune transcription fournie : brancher un moteur ASR (interfaces.AsrEngine)")
        clean = [Segment(s.index, s.start_ms, s.end_ms, s.speaker, s.text, min(s.confidence, CLEAN_CONFIDENCE))
                 for s in call.segments]
        segments, wer_estimated = clean, None
        if self.noise_wer:
            seed = zlib.crc32(call.call_id.encode()) ^ self.seed
            segments = simulate_noise(clean, self.noise_wer, seed)
            # En simulation, la référence est connue : le WER « estimé » est le WER mesuré.
            wer_estimated = round(corpus_wer((a.text, b.text) for a, b in zip(clean, segments, strict=True)), 3)
        words = [max(1, word_count(s.text)) for s in segments]
        confidence = sum(s.confidence * w for s, w in zip(segments, words, strict=True)) / sum(words)
        return AsrResult(
            segments=segments,
            status="ok",
            engine=self.engine,
            asr_confidence=round(confidence, 3),
            wer_estimated=wer_estimated,
            audio_seconds=max(s.end_ms for s in segments) / 1000,
            speakers_assigned=all(s.speaker in ("agent", "client", "third_party") for s in segments),
        )
