"""Montants en euros : « 350 euros », « 1 200 € », « 1.200,50 € », « trois cent cinquante euros »,
« 350 balles »."""

from __future__ import annotations

import re
from dataclasses import dataclass

from canon_appels.normalize.numbers import NUMBER_WORDS, parse_number_tokens
from canon_appels.text import fold_aligned, token_spans

CURRENCY = r"(?:€|euros?|eur|balles|boules)"
_DIGITS_RE = re.compile(
    rf"(?<![\d.,])(\d{{1,3}}(?:[ . ]\d{{3}})+|\d+)(?:[,.](\d{{1,2}}))?\s*{CURRENCY}(?![a-z])"
)
_CURRENCY_WORDS = {"euro", "euros", "eur", "balles", "boules"}


@dataclass
class AmountMention:
    start: int
    end: int
    raw: str
    value: float
    confidence: float


def parse_amounts(text: str) -> list[AmountMention]:
    folded = fold_aligned(text)
    found: list[AmountMention] = []
    for m in _DIGITS_RE.finditer(folded):
        integer = re.sub(r"[ . ]", "", m.group(1))
        value = float(integer) + (float(f"0.{m.group(2)}") if m.group(2) else 0.0)
        found.append(AmountMention(m.start(), m.end(), text[m.start() : m.end()], value, 0.9))
    taken = [(a.start, a.end) for a in found]
    spans = token_spans(text)
    toks = [t for t, _, _ in spans]
    i = 0
    while i < len(toks):
        if toks[i] in NUMBER_WORDS and toks[i] != "zero":
            value, consumed = parse_number_tokens(toks, i)
            nxt = i + consumed
            if value and consumed and nxt < len(toks) and toks[nxt] in _CURRENCY_WORDS:
                start, end = spans[i][1], spans[nxt][2]
                if all(end <= a or start >= b for a, b in taken):
                    cents = 0.0
                    # « trente euros cinquante »
                    if nxt + 1 < len(toks) and toks[nxt + 1] in NUMBER_WORDS:
                        c_value, c_consumed = parse_number_tokens(toks, nxt + 1)
                        if c_value is not None and c_value < 100 and c_consumed:
                            cents = c_value / 100
                            end = spans[nxt + c_consumed][2]
                    found.append(AmountMention(start, end, text[start:end], float(value) + cents, 0.85))
                i = nxt + 1
                continue
            i += max(consumed, 1)
            continue
        i += 1
    return sorted(found, key=lambda a: a.start)
