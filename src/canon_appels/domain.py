"""Pack métier : vocabulaire, lexiques, indices et pondérations propres à une activité.

Le code du pipeline est générique. Tout ce qui dépend du métier (intentions, types
d'entités et rôles, lieux, catégories, indices des règles, champs CRM, pondérations du
scoring) est décrit dans un fichier JSON. L'exemple fourni, domain/exemple-location.json,
décrit une entreprise fictive de location de véhicules. Adapter le canon à une autre
activité, c'est écrire un autre pack (voir docs/architecture.md).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from canon_appels.config import DOMAIN_PATH
from canon_appels.text import fold


@dataclass(frozen=True)
class CrmField:
    field: str
    entity: str
    role: str | None
    critical: bool


@dataclass(frozen=True)
class Place:
    code: str
    label: str
    aliases: tuple[str, ...]


def cue_regex(cue: str) -> re.Pattern[str]:
    """Indice replié, cherché sur frontières de mots ; « rend* » vaut pour tout mot en rend-."""
    if cue.endswith("*"):
        return re.compile(rf"(?<![a-z0-9]){re.escape(fold(cue[:-1]))}[a-z]*")
    return re.compile(rf"(?<![a-z0-9]){re.escape(fold(cue))}(?![a-z0-9])")


class Domain:
    def __init__(self, data: dict):
        self.data = data
        self.version: str = data["domain_version"]
        self.company: str = data["company"]

        self.intents: tuple[str, ...] = tuple(i["code"] for i in data["intents"])
        self.intent_labels: dict[str, str] = {i["code"]: i["label"] for i in data["intents"]}
        self.sales_intents = frozenset(i["code"] for i in data["intents"] if i.get("sales"))
        self.fallback_intent: str = data["fallback_intent"]
        self.intent_cues = {k: tuple((cue_regex(p), float(w)) for p, w in v) for k, v in data["intent_cues"].items()}
        self.negative_cues = {k: tuple((cue_regex(p), float(w)) for p, w in v) for k, v in data.get("negative_cues", {}).items()}

        self.entity_types: dict[str, dict] = {e["code"]: e for e in data["entity_types"]}
        self.critical_types = frozenset(c for c, e in self.entity_types.items() if e["critical"])
        self.role_cues: dict[str, dict[str, tuple[re.Pattern[str], ...]]] = {
            t: {role: tuple(cue_regex(c) for c in cues) for role, cues in roles.items()}
            for t, roles in data["role_cues"].items()
        }

        # Sans indice explicite, pour une intention commerciale : 1re mention = 1er rôle, etc.
        self.ordered_roles: dict[str, tuple[str, ...]] = {k: tuple(v) for k, v in data.get("ordered_roles", {}).items()}
        self.speaker_default_roles: dict[str, dict[str, str]] = data.get("speaker_default_roles", {})

        self.places = tuple(Place(p["code"], p["label"], tuple(fold(a) for a in p["aliases"])) for p in data["places"])
        self.place_labels = {p.code: p.label for p in self.places}
        self.categories = {c["code"]: tuple(fold(a) for a in c["aliases"]) for c in data["vehicle_categories"]}
        self.category_labels = {c["code"]: c["label"] for c in data["vehicle_categories"]}
        self.reference_re = re.compile(data["reference_pattern"], re.IGNORECASE)
        self.reference_format: str = data["reference_format"]

        self.outcomes: tuple[str, ...] = tuple(o["code"] for o in data["outcomes"])
        self.outcome_labels = {o["code"]: o["label"] for o in data["outcomes"]}
        self.outcome_next_step = {o["code"]: o["next_step"] for o in data["outcomes"]}
        self.outcome_cues = {k: tuple(cue_regex(c) for c in v) for k, v in data["outcome_cues"].items()}
        self.outcome_priority: tuple[str, ...] = tuple(data["outcome_priority"])
        self.default_outcome: dict[str, str] = data["default_outcome"]

        self.required_information: dict[str, tuple[str, ...]] = {k: tuple(v) for k, v in data["required_information"].items()}
        self.information_labels: dict[str, str] = data["information_labels"]
        self.crm_fields = tuple(
            CrmField(f["field"], f["entity"], f["role"], self.entity_types[f["entity"]]["critical"]) for f in data["crm_fields"]
        )
        self.date_order: tuple[tuple[str, str], ...] = tuple(tuple(pair) for pair in data.get("date_order", []))
        self.lead_statuses: tuple[str, ...] = tuple(data["lead_statuses"])
        self.final_statuses = frozenset(data["final_statuses"])
        self.scoring: dict = data["scoring"]
        self.next_best_actions: dict = data["next_best_actions"]

    def roles(self, entity_type: str) -> tuple[str | None, ...]:
        return tuple(self.entity_types[entity_type]["roles"])

    def place_aliases(self) -> list[tuple[str, str]]:
        """(alias replié, code), du plus long au plus court : « gare maritime » avant « gare »."""
        pairs = [(alias, p.code) for p in self.places for alias in p.aliases]
        return sorted(pairs, key=lambda pair: -len(pair[0]))

    def category_aliases(self) -> list[tuple[str, str]]:
        pairs = [(alias, code) for code, aliases in self.categories.items() for alias in aliases]
        return sorted(pairs, key=lambda pair: -len(pair[0]))

    def default_outcome_for(self, intent: str) -> str:
        return self.default_outcome.get(intent, self.default_outcome["*"])

    def information_key(self, entity_type: str, role: str | None) -> str:
        return f"{entity_type}/{role}" if role else entity_type


@lru_cache(maxsize=4)
def load_domain(path: Path = DOMAIN_PATH) -> Domain:
    return Domain(json.loads(Path(path).read_text(encoding="utf-8")))
