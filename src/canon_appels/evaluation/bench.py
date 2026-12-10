"""Benchmark de performance : latence par étape et totale (p50, p95), débit, coût par
minute d'audio, comparés aux cibles de config.py.

Le profil de référence tourne en local, sans moteur ASR ni LLM : ses latences mesurent la
chaîne elle-même (orchestration, masquage, NLU, résumé, scoring, garde-fous, validation du
contrat). Un moteur réel branché via `interfaces` est mesuré de la même façon : ce sont
alors ses latences et son coût qui dominent.
"""

from __future__ import annotations

import platform
import time

from canon_appels.config import EUR_PER_AUDIO_MINUTE, TARGET_EUR_PER_AUDIO_MINUTE, TARGET_LATENCY_MS
from canon_appels.corpus import GoldCall
from canon_appels.evaluation.metrics import percentile
from canon_appels.pipeline import Pipeline

STAGES = ("asr", "diarization", "nlu", "summary", "scoring")


def benchmark(pipeline: Pipeline, calls: list[GoldCall], repeats: int = 3) -> dict:
    wall_ms: list[float] = []
    stages: dict[str, list[int]] = {s: [] for s in STAGES}
    audio_minutes = 0.0
    started = time.perf_counter()
    for _ in range(repeats):
        for gc in calls:
            t = time.perf_counter()
            contract = pipeline.analyze(gc.call)
            wall_ms.append((time.perf_counter() - t) * 1000)
            for stage in STAGES:
                stages[stage].append(contract["versioning"]["latency_ms"][stage])
            audio_minutes += contract["versioning"]["cost"]["audio_minutes"]
    elapsed = time.perf_counter() - started
    p95 = percentile(wall_ms, 0.95) or 0.0
    return {
        "calls": len(calls),
        "repeats": repeats,
        "environment": {"python": platform.python_version(), "platform": platform.platform(), "machine": platform.machine()},
        "latency_ms": {
            "total": {"p50": percentile(wall_ms, 0.5), "p95": p95, "max": max(wall_ms, default=0.0)},
            **{s: {"p50": percentile(v, 0.5), "p95": percentile(v, 0.95)} for s, v in stages.items()},
        },
        "throughput_calls_per_second": len(wall_ms) / elapsed if elapsed else None,
        "audio_minutes_per_call": audio_minutes / len(wall_ms) if wall_ms else None,
        "eur_per_audio_minute": EUR_PER_AUDIO_MINUTE,
        "targets": {
            "latency_p95_ms": {"target": TARGET_LATENCY_MS, "met": p95 <= TARGET_LATENCY_MS},
            "eur_per_audio_minute": {"target": TARGET_EUR_PER_AUDIO_MINUTE,
                                     "met": EUR_PER_AUDIO_MINUTE <= TARGET_EUR_PER_AUDIO_MINUTE},
        },
    }
