"""Dates en français, résolues par rapport à la date de l'appel.

Couvre : « le 14 juillet », « le quatorze juillet », « le 1er août », « 14/07 », « du 3 au
10 août », « du 28 juillet au 4 août », « entre le 3 et le 10 août », « demain »,
« après-demain », « samedi prochain », « ce week-end », « dans trois jours »,
« la semaine prochaine », « mi-août », « le 14 » (mois implicite).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from canon_appels.normalize.numbers import number_to_words
from canon_appels.text import fold_aligned

MONTHS = {
    "janvier": 1, "janv": 1, "fevrier": 2, "fevr": 2, "fev": 2, "mars": 3, "avril": 4, "avr": 4, "mai": 5,
    "juin": 6, "juillet": 7, "juil": 7, "aout": 8, "septembre": 9, "octobre": 10, "oct": 10,
    "novembre": 11, "nov": 11, "decembre": 12, "dec": 12,
}
WEEKDAYS = {"lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4, "samedi": 5, "dimanche": 6}


def _day_words() -> dict[str, int]:
    words = {"premier": 1, "1er": 1}
    for n in range(1, 32):
        words[fold_aligned(number_to_words(n)).replace("  ", " ")] = n
    return words


DAY_WORDS = _day_words()
_DAY_ALT = "|".join(sorted((re.escape(w) for w in DAY_WORDS), key=len, reverse=True))
_MONTH_ALT = "|".join(sorted(MONTHS, key=len, reverse=True))
_WEEKDAY_ALT = "|".join(WEEKDAYS)
DAY = rf"(?:(\d{{1,2}})(?:er)?|({_DAY_ALT}))"
MONTH = rf"({_MONTH_ALT})"
YEAR = r"(20\d{2})"
B = r"(?<![a-z0-9])"  # frontière gauche
E = r"(?![a-z0-9])"  # frontière droite


@dataclass
class DateMention:
    start: int
    end: int
    raw: str
    value: date
    part: str  # single | start | end
    confidence: float


def _day(num: str | None, word: str | None) -> int | None:
    if num:
        return int(num)
    if word:
        return DAY_WORDS.get(re.sub(r"\s+", " ", word))
    return None


def _make(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def resolve(month: int, day: int, ref: date, prefer_future: bool, year: int | None = None) -> date | None:
    """Choisit l'année : la prochaine occurrence (demande de location) ou la plus proche (incident)."""
    if year:
        return _make(year, month, day)
    candidates = [d for d in (_make(ref.year + k, month, day) for k in (-1, 0, 1)) if d]
    if not candidates:
        return None
    if prefer_future:
        future = [d for d in candidates if d >= ref - timedelta(days=1)]
        return min(future) if future else max(candidates)
    return min(candidates, key=lambda d: abs((d - ref).days))


def _next_weekday(ref: date, weekday: int, strictly_after: bool = True) -> date:
    delta = (weekday - ref.weekday()) % 7
    if delta == 0 and strictly_after:
        delta = 7
    return ref + timedelta(days=delta)


_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "range",
        re.compile(
            rf"{B}(?:du|depuis le)\s+(?:(?:{_WEEKDAY_ALT})\s+)?{DAY}(?:\s+{MONTH})?\s+(?:au|jusqu au)\s+"
            rf"(?:(?:{_WEEKDAY_ALT})\s+)?{DAY}\s+{MONTH}(?:\s+{YEAR})?{E}"
        ),
    ),
    (
        "between",
        re.compile(
            rf"{B}entre\s+le\s+{DAY}(?:\s+{MONTH})?\s+et\s+le\s+{DAY}\s+{MONTH}(?:\s+{YEAR})?{E}"
        ),
    ),
    ("numeric", re.compile(rf"{B}(\d{{1,2}})\s?[/.-]\s?(\d{{1,2}})(?:\s?[/.-]\s?(\d{{2,4}}))?{E}")),
    ("single", re.compile(rf"{B}(?:(?:{_WEEKDAY_ALT})\s+)?{DAY}\s+{MONTH}(?:\s+{YEAR})?{E}")),
    ("mid", re.compile(rf"{B}mi\s+{MONTH}{E}")),
    ("relative", re.compile(rf"{B}(apres\s+demain|avant\s+hier|aujourd\s+hui|demain|hier|ce\s+soir|ce\s+matin|ce\s+midi){E}")),
    ("in_days", re.compile(rf"{B}dans\s+(\d+|{_DAY_ALT})\s+(jours?|semaines?){E}")),
    ("weekend", re.compile(rf"{B}(ce\s+week\s?end|le\s+week\s?end\s+prochain|week\s?end\s+prochain){E}")),
    ("next_week", re.compile(rf"{B}(la\s+semaine\s+prochaine){E}")),
    ("weekday", re.compile(rf"{B}({_WEEKDAY_ALT})(?:\s+(prochain|qui\s+vient|en\s+huit))?{E}")),
    (
        "day_only",
        re.compile(
            rf"{B}le\s+{DAY}{E}(?!\s*(?:h{E}|heures?|euros?|personnes?|jours?|places?|ans?|minutes?|kilometres?|km|%|ou\s|et\s))"
        ),
    ),
]


def parse_dates(text: str, ref: date, prefer_future: bool = True) -> list[DateMention]:
    folded = fold_aligned(text)
    taken: list[tuple[int, int]] = []
    found: list[DateMention] = []

    def free(s: int, e: int) -> bool:
        return all(e <= a or s >= b for a, b in taken)

    def add(s: int, e: int, value: date | None, part: str, conf: float) -> None:
        if value is None:
            return
        found.append(DateMention(s, e, text[s:e], value, part, conf))

    for kind, pattern in _PATTERNS:
        for m in pattern.finditer(folded):
            s, e = m.start(), m.end()
            if not free(s, e):
                continue
            g = m.groups()
            if kind in ("range", "between"):
                d1 = _day(g[0], g[1])
                m1 = MONTHS.get(g[2]) if g[2] else None
                d2 = _day(g[3], g[4])
                m2 = MONTHS[g[5]]
                year = int(g[6]) if g[6] else None
                if d1 is None or d2 is None:
                    continue
                if m1 is None:
                    m1 = m2 if d1 <= d2 else (m2 - 2) % 12 + 1
                end_date = resolve(m2, d2, ref, prefer_future, year)
                if end_date is None:
                    continue
                start_year = end_date.year if m1 <= m2 else end_date.year - 1
                start_date = _make(start_year, m1, d1)
                if start_date is None or start_date > end_date:
                    continue
                # positions approximatives des deux bornes pour retrouver le segment brut
                mid = folded.find(" au ", s, e)
                if mid < 0:
                    mid = folded.find(" et ", s, e)
                if mid < 0:
                    mid = folded.find(" jusqu au ", s, e)
                mid = mid if mid > s else (s + e) // 2
                add(s, mid, start_date, "start", 0.9)
                add(mid + 1, e, end_date, "end", 0.9)
            elif kind == "numeric":
                day_, month_ = int(g[0]), int(g[1])
                year = None
                if g[2]:
                    year = int(g[2]) if len(g[2]) == 4 else 2000 + int(g[2])
                if not (1 <= month_ <= 12 and 1 <= day_ <= 31):
                    continue
                add(s, e, resolve(month_, day_, ref, prefer_future, year), "single", 0.85)
            elif kind == "single":
                d = _day(g[0], g[1])
                if d is None:
                    continue
                add(s, e, resolve(MONTHS[g[2]], d, ref, prefer_future, int(g[3]) if g[3] else None), "single", 0.9)
            elif kind == "mid":
                add(s, e, resolve(MONTHS[g[0]], 15, ref, prefer_future), "single", 0.6)
            elif kind == "relative":
                word = re.sub(r"\s+", " ", g[0])
                offset = {"aujourd hui": 0, "ce soir": 0, "ce matin": 0, "ce midi": 0, "demain": 1,
                          "apres demain": 2, "hier": -1, "avant hier": -2}[word]
                add(s, e, ref + timedelta(days=offset), "single", 0.9)
            elif kind == "in_days":
                n = int(g[0]) if g[0].isdigit() else DAY_WORDS.get(re.sub(r"\s+", " ", g[0]))
                if n is None:
                    continue
                days = n * 7 if g[1].startswith("semaine") else n
                add(s, e, ref + timedelta(days=days), "single", 0.75)
            elif kind == "weekend":
                saturday = _next_weekday(ref, 5, strictly_after=False)
                if "prochain" in g[0] and saturday - ref < timedelta(days=2):
                    saturday += timedelta(days=7)
                add(s, e, saturday, "single", 0.7)
            elif kind == "next_week":
                add(s, e, _next_weekday(ref, 0), "single", 0.55)
            elif kind == "weekday":
                target = _next_weekday(ref, WEEKDAYS[g[0]])
                if g[1] and "huit" in g[1]:
                    target += timedelta(days=7)
                add(s, e, target, "single", 0.75)
            elif kind == "day_only":
                d = _day(g[0], g[1])
                if d is None or not 1 <= d <= 31:
                    continue
                month_ = ref.month if d >= ref.day else ref.month % 12 + 1
                year = ref.year if month_ >= ref.month else ref.year + 1
                add(s, e, _make(year, month_, d), "single", 0.6)
            taken.append((s, e))
    return sorted(found, key=lambda dm: dm.start)
