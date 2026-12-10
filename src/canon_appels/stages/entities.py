"""Extraction d'entités par règles : dates, lieux, montants, catégorie de véhicule,
passagers, référence de dossier, chacune avec un rôle métier et une confiance.

Version volontairement simple. Le rôle vient de l'indice le plus proche dans le contexte
gauche de la mention (`role_cues` du pack métier) ; à défaut, pour une intention
commerciale, l'ordre d'apparition décide (première date = départ, seconde = retour), avec
une confiance réduite. Une même valeur répétée renforce la confiance (mentions
concordantes) ; deux valeurs différentes pour un même rôle critique sont signalées comme
conflit, ce qui bloque l'écriture automatique.
"""

from __future__ import annotations

import re
from datetime import date

from canon_appels.domain import Domain
from canon_appels.models import Entity, Segment
from canon_appels.normalize.amounts import parse_amounts
from canon_appels.normalize.dates import parse_dates
from canon_appels.normalize.numbers import parse_number_tokens
from canon_appels.text import fold_aligned, tokens

# Confiance de base quand le normaliseur n'en fournit pas (lieux, catégories, passagers, références).
BASE_CONFIDENCE = {"lieu": 0.95, "vehicule": 0.92, "passagers": 0.9, "reference": 0.93}
IMPLICIT_ROLE_PENALTY = 0.06  # rôle déduit de l'ordre ou du locuteur, sans indice explicite
CONCORDANT_BONUS = 0.03  # par mention supplémentaire de la même valeur
CONFLICT_MIN_CONFIDENCE = 0.5
_PASSENGERS_RE = re.compile(
    r"(?<![a-z0-9])(?:nous serons|nous sommes|on sera|on est|pour)\s+(?P<n>\d+|[a-z]+)\s+"
    r"(?:personnes|passagers|adultes)(?![a-z])"
)


def _left_context(folded: str, start: int, width: int = 40) -> str:
    """Contexte gauche de la mention, limité à la phrase en cours."""
    before = folded[max(0, start - width) : start]
    cut = max(before.rfind(c) for c in ".?!;")
    return before[cut + 1 :] if cut >= 0 else before


def _cue_role(context: str, cues: dict[str, tuple[re.Pattern[str], ...]]) -> str | None:
    """Rôle dont l'indice est le plus proche de la mention."""
    best, best_end = None, -1
    for role, patterns in cues.items():
        for pattern in patterns:
            for m in pattern.finditer(context):
                if m.end() > best_end:
                    best, best_end = role, m.end()
    return best


def _find_aliases(folded: str, aliases: list[tuple[str, str]]) -> list[tuple[int, int, str]]:
    """Occurrences des alias, le plus long d'abord, sans chevauchement."""
    taken: list[tuple[int, int, str]] = []
    for alias, code in aliases:
        for m in re.finditer(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", folded):
            if all(m.end() <= s or m.start() >= e for s, e, _ in taken):
                taken.append((m.start(), m.end(), code))
    return sorted(taken)


class _Collector:
    def __init__(self, domain: Domain, sales: bool):
        self.domain = domain
        self.sales = sales
        self.mentions: list[Entity] = []
        self.first_value: dict[tuple[str, str], object] = {}  # (type, rôle) → première valeur attribuée

    def role(self, type_: str, value: object, context: str, speaker: str, part: str = "single") -> tuple[str | None, bool]:
        ordered = self.domain.ordered_roles.get(type_, ())
        if part in ("start", "end") and len(ordered) >= 2:  # « du 12 au 19 juillet »
            return (ordered[0] if part == "start" else ordered[1]), True
        cue = _cue_role(context, self.domain.role_cues.get(type_, {}))
        if cue:
            return cue, True
        for (t, r), v in self.first_value.items():
            if t == type_ and v == value:
                return r, True  # confirmation d'une valeur déjà attribuée
        if not self.sales:
            return None, False
        for r in ordered:
            if (type_, r) not in self.first_value:
                return r, False
        by_speaker = self.domain.speaker_default_roles.get(type_, {})
        return by_speaker.get(speaker), False

    def add(self, type_: str, role: str | None, raw: str, value: object, seg: Segment, explicit: bool,
            parser_confidence: float | None = None) -> None:
        base = parser_confidence if parser_confidence is not None else BASE_CONFIDENCE[type_]
        confidence = base * seg.confidence - (0.0 if explicit else IMPLICIT_ROLE_PENALTY)
        if role is not None:
            self.first_value.setdefault((type_, role), value)
        self.mentions.append(Entity(type_, role, raw.strip(), value, round(max(0.05, min(0.99, confidence)), 3),
                                    type_ in self.domain.critical_types, seg.index))


def extract_entities(segments: list[Segment], ref: date, intent: str, domain: Domain) -> tuple[list[Entity], list[str]]:
    col = _Collector(domain, intent in domain.sales_intents)
    place_aliases, category_aliases = domain.place_aliases(), domain.category_aliases()
    for seg in segments:
        text = seg.text
        folded = fold_aligned(text)
        found: list[tuple[int, str, object, str, str, float | None]] = []  # (début, type, valeur, brut, part, confiance)
        for m in parse_dates(text, ref):
            found.append((m.start, "date", m.value.isoformat(), m.raw, m.part, m.confidence))
        for start, end, code in _find_aliases(folded, place_aliases):
            found.append((start, "lieu", code, text[start:end], "single", None))
        for m in parse_amounts(text):
            found.append((m.start, "montant", m.value, m.raw, "single", m.confidence))
        for start, type_, value, raw, part, conf in sorted(found, key=lambda f: f[0]):
            role, explicit = col.role(type_, value, _left_context(folded, start), seg.speaker, part)
            col.add(type_, role, raw, value, seg, explicit, conf)

        for start, end, code in _find_aliases(folded, category_aliases):
            col.add("vehicule", "category", text[start:end], code, seg, True)
        for m in _PASSENGERS_RE.finditer(folded):
            n_text = m.group("n")
            n = int(n_text) if n_text.isdigit() else parse_number_tokens(tokens(n_text), 0)[0]
            if n and 1 <= n <= 9:
                col.add("passagers", None, text[m.start() : m.end()], n, seg, True)
        for m in domain.reference_re.finditer(text):
            col.add("reference", None, m.group(0), domain.reference_format.format(digits=m.group(1)), seg, True)
    return _merge(col.mentions, domain)


def _merge(mentions: list[Entity], domain: Domain) -> tuple[list[Entity], list[str]]:
    """Une entité par (type, rôle, valeur) ; conflits = valeurs différentes pour un même rôle critique."""
    groups: dict[tuple[str, str | None, str], list[Entity]] = {}
    for e in mentions:
        groups.setdefault((e.type, e.role, str(e.normalized_value)), []).append(e)
    merged = []
    for items in groups.values():
        best = max(items, key=lambda e: e.confidence)
        bonus = CONCORDANT_BONUS * (len(items) - 1)
        merged.append(Entity(best.type, best.role, best.raw_value, best.normalized_value,
                             round(min(0.99, best.confidence + bonus), 3), best.critical, best.segment_index))
    conflicts = []
    by_role: dict[tuple[str, str], set[str]] = {}
    for e in merged:
        if e.role is not None and e.type in domain.critical_types and e.confidence >= CONFLICT_MIN_CONFIDENCE:
            by_role.setdefault((e.type, e.role), set()).add(str(e.normalized_value))
    for (type_, role), values in sorted(by_role.items()):
        if len(values) > 1:
            conflicts.append(f"{type_}:{role}")
    return sorted(merged, key=lambda e: (e.segment_index or 0, e.type)), conflicts
