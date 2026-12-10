"""Nombres écrits en toutes lettres (français de France, de Belgique et de Suisse)."""

from __future__ import annotations

UNITS = {
    "zero": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7,
    "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14,
    "quinze": 15, "seize": 16,
}
TENS = {
    "vingt": 20, "vingts": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60,
    # Belgique / Suisse (touristes)
    "septante": 70, "huitante": 80, "octante": 80, "nonante": 90,
}
NUMBER_WORDS = frozenset(UNITS) | frozenset(TENS) | {"cent", "cents", "mille", "million", "millions"}
_MULTIPLIERS = frozenset({"cent", "cents", "mille", "million", "millions"})


def parse_number_tokens(toks: list[str], start: int = 0) -> tuple[int | None, int]:
    """Lit un nombre en toutes lettres à partir de `toks[start]` (tokens repliés).

    Retourne (valeur, nombre de tokens consommés) ou (None, 0). Gère « vingt et un »,
    « soixante-dix », « quatre-vingt-dix-neuf », « deux mille vingt-six », « septante ».
    Un token purement numérique isolé est accepté (« 350 »).
    """
    if start < len(toks) and toks[start].isdigit():
        return int(toks[start]), 1
    total = 0
    current = 0
    seen = False
    prev = ""
    j = start
    while j < len(toks):
        tok = toks[j]
        if tok == "et" and seen and j + 1 < len(toks) and toks[j + 1] in ("un", "une", "onze"):
            j += 1
            prev = tok
            continue
        if tok in UNITS:
            unit = UNITS[tok]
            if not seen or prev == "et" or prev in _MULTIPLIERS:
                pass
            elif prev in TENS and 0 < unit < 10:
                pass  # vingt-deux
            elif prev in TENS and 10 <= unit <= 16 and current % 100 in (60, 80):
                pass  # soixante-douze, quatre-vingt-seize
            elif prev == "dix" and tok in ("sept", "huit", "neuf"):
                pass  # dix-sept, soixante-dix-neuf
            else:
                break  # « deux trois », « onze douze » : nombres distincts (numéros dictés)
            if not seen and unit == 0:
                return 0, 1
            current += unit
        elif tok in TENS:
            if tok.startswith("vingt") and prev == "quatre" and current % 100 == 4:
                current += 76  # quatre-vingt(s) = 80
            elif not seen or prev in _MULTIPLIERS:
                current += TENS[tok]
            else:
                break
        elif tok in ("cent", "cents"):
            if current >= 100:
                break
            current = (current or 1) * 100
        elif tok == "mille":
            total += (current or 1) * 1000
            current = 0
        elif tok in ("million", "millions"):
            total += (current or 1) * 1_000_000
            current = 0
        else:
            break
        seen = True
        prev = tok
        j += 1
    if not seen:
        return None, 0
    return total + current, j - start


def words_to_number(text: str) -> int | None:
    from canon_appels.text import tokens

    toks = tokens(text)
    value, consumed = parse_number_tokens(toks)
    return value if consumed == len(toks) and consumed > 0 else None


_UNITS_TEXT = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze",
               "douze", "treize", "quatorze", "quinze", "seize"]
_TENS_TEXT = {20: "vingt", 30: "trente", 40: "quarante", 50: "cinquante", 60: "soixante", 80: "quatre-vingt"}


def number_to_words(n: int) -> str:
    """Écriture française (orthographe traditionnelle) de 0 à 999 999, pour le générateur."""
    if n < 0:
        raise ValueError(n)
    if n < 17:
        return _UNITS_TEXT[n]
    if n < 20:
        return "dix-" + _UNITS_TEXT[n - 10]
    if n < 100:
        tens, unit = divmod(n, 10)
        if tens in (7, 9):
            base = _TENS_TEXT[60 if tens == 7 else 80]
            rest = 10 + unit
            if tens == 7 and unit == 1:
                return f"{base} et onze"
            return f"{base}-{number_to_words(rest)}"
        base = _TENS_TEXT[tens * 10]
        if unit == 0:
            return base + ("s" if tens == 8 else "")
        if unit == 1 and tens != 8:
            return f"{base} et un"
        return f"{base}-{_UNITS_TEXT[unit]}"
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        head = "cent" if hundreds == 1 else f"{_UNITS_TEXT[hundreds]} cent" + ("s" if rest == 0 else "")
        return head if rest == 0 else f"{head} {number_to_words(rest)}"
    thousands, rest = divmod(n, 1000)
    head = "mille" if thousands == 1 else f"{number_to_words(thousands)} mille"
    return head if rest == 0 else f"{head} {number_to_words(rest)}"
