from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from canon_appels.corpus import load_corpus
from canon_appels.domain import load_domain
from canon_appels.models import CallInput, Segment
from canon_appels.pipeline import Pipeline
from canon_appels.synth import generate, write_corpus

TZ = ZoneInfo("Europe/Paris")


@pytest.fixture(scope="session")
def domain():
    return load_domain()


@pytest.fixture(scope="session")
def corpus(tmp_path_factory):
    path = tmp_path_factory.mktemp("corpus") / "calls.jsonl"
    write_corpus(generate(n=120, seed=11), path)
    return load_corpus(path)


@pytest.fixture()
def pipeline(domain):
    return Pipeline(domain)


def make_call(turns: list[tuple[str, str]], call_id: str = "call_test0001", when: datetime | None = None) -> CallInput:
    segments = [Segment(i, i * 3000, i * 3000 + 2500, speaker, text, 0.98) for i, (speaker, text) in enumerate(turns)]
    return CallInput(call_id=call_id, started_at=when or datetime(2026, 6, 1, 10, 0, tzinfo=TZ),
                     duration_seconds=len(turns) * 3, lead_id="lead_test0001", agent_id="agent_test01", segments=segments)


RESERVATION = [
    ("agent", "Exemple Location bonjour, Julie à l'appareil, que puis-je pour vous ?"),
    ("client", "Bonjour, je voudrais réserver une citadine du 12 au 19 juillet."),
    ("agent", "Très bien. Vous la récupéreriez dans quelle agence ?"),
    ("client", "Je la récupère à l'aéroport et je la rends à la gare maritime."),
    ("agent", "Pour ces dates, ça vous fera 320 euros au total."),
    ("client", "Je vais réfléchir, vous pouvez m'envoyer ça par mail ?"),
    ("agent", "Bien sûr, je vous envoie le devis par mail tout de suite."),
]
