"""Outils de normalisation de texte français (casse, accents, tokens)."""

from __future__ import annotations

import re
import unicodedata

_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "`": "'", "´": "'", "–": "-", "—": "-", " ": " "})
_WORD_RE = re.compile(r"[a-z0-9]+(?:[.,][0-9]+)?")
_FILLERS = {"euh", "heu", "hum", "hm", "bah", "ben", "voila", "alors", "bon", "donc", "quoi", "hein", "ouais"}


def clean(text: str) -> str:
    """Uniformise apostrophes, tirets et espaces sans toucher à la casse."""
    return re.sub(r"\s+", " ", text.translate(_APOSTROPHES)).strip()


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def fold(text: str) -> str:
    """Minuscules sans accents, apostrophes et tirets remplacés par des espaces."""
    folded = strip_accents(clean(text).lower())
    return re.sub(r"\s+", " ", re.sub(r"['\-]", " ", folded)).strip()


def tokens(text: str) -> list[str]:
    return _WORD_RE.findall(fold(text))


def content_tokens(text: str) -> list[str]:
    """Tokens sans mots de remplissage (euh, ben, voilà...)."""
    return [t for t in tokens(text) if t not in _FILLERS]


def fold_aligned(text: str) -> str:
    """Comme `fold`, mais caractère par caractère : les positions restent alignées sur `text`.

    Indispensable pour retrouver la valeur brute (et masquer) à partir d'un motif
    recherché dans le texte replié.
    """
    out = []
    for ch in text:
        if ch in "'’‘`´-–—":
            out.append(" ")
            continue
        low = ch.lower()
        stripped = strip_accents(low)
        out.append(stripped if len(stripped) == 1 else low if len(low) == 1 else ch)
    return "".join(out)


_SPAN_RE = re.compile(r"[^\W_]+")


def token_spans(text: str) -> list[tuple[str, int, int]]:
    """Tokens repliés avec leurs positions dans le texte d'origine."""
    aligned = fold_aligned(text)
    return [(m.group(0), m.start(), m.end()) for m in _SPAN_RE.finditer(aligned)]


def contains_phrase(folded_text: str, phrase: str) -> bool:
    """Recherche d'une expression sur frontières de mots dans un texte déjà replié."""
    return re.search(rf"(?<![a-z0-9]){re.escape(fold(phrase))}(?![a-z0-9])", folded_text) is not None


def word_count(text: str) -> int:
    return len(tokens(text))
