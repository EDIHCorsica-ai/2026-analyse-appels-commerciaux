"""Masquage des données personnelles (avant toute analyse) et pseudonymisation des
identifiants techniques.

Catégories masquées : téléphone, e-mail, nom, adresse postale, IBAN, numéro de carte.
Chaque valeur est remplacée par une étiquette ([TELEPHONE], [NOM]…) ; seul le nombre de
masquages par catégorie sort du pipeline (`transcription.pii_masked_counts`). Version de
référence par motifs et lexique : un modèle de reconnaissance d'entités nommées peut la
compléter pour les noms hors lexique sans changer l'interface `mask_pii`. Le masquage est
conservateur : mieux vaut masquer un mot de trop qu'oublier un nom.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass

from canon_appels.config import pseudo_key
from canon_appels.text import clean

TAGS = {
    "phone": "[TELEPHONE]",
    "email": "[EMAIL]",
    "name": "[NOM]",
    "address": "[ADRESSE]",
    "iban": "[IBAN]",
    "card": "[CARTE]",
}
CATEGORIES = tuple(TAGS)

# Prénoms et noms courants, dont ceux du corpus synthétique ; à compléter, ou à remplacer par un NER.
FIRST_NAMES = frozenset(
    """Julie Camille Léa Manon Chloé Sarah Inès Emma Marie Sophie Claire Laura Pauline Mathilde Élodie Céline Nadia
    Fatima Lucas Hugo Louis Nathan Thomas Julien Nicolas Antoine Pierre Paul Marc Maxime Romain Karim Mehdi Yanis
    Kevin David""".split()
)
LAST_NAMES = frozenset(
    """Martin Bernard Dubois Durand Moreau Laurent Simon Michel Lefebvre Leroy Roux Morel Fournier Girard Bonnet
    Dupont Lambert Fontaine Rousseau Vincent Muller Faure André Mercier Garnier Chevalier François Legrand Gauthier
    Perrin Robin Clément Morin Henry Roussel Gautier Masson Marchand Duval Denis Dumont Benali Haddad Nguyen""".split()
)

_NAME = r"[A-ZÀ-Ý][a-zà-ÿ]+(?:-[A-ZÀ-Ý][a-zà-ÿ]+)?"
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_IBAN_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,3})?(?![A-Za-z0-9])")
_CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_PHONE_RE = re.compile(r"(?<![\w+])(?:\+\d{1,3}|00\d{1,3}|0)[\s.-]?\d(?:[\s.-]?\d){7,11}(?!\d)")
_ADDRESS_RE = re.compile(
    r"(?<!\w)\d{1,4}(?:\s?(?i:bis|ter))?,?\s+"
    r"(?i:rue|avenue|boulevard|bd|chemin|route|place|impasse|allée|allee|quai|cours|résidence|residence)\s+"
    r"(?:(?i:de la|de l'|du|des|de|d')\s?)?[A-ZÀ-Ý][\w'-]*(?:\s+[A-ZÀ-Ý][\w'-]*){0,3}"
)
_INTRO_RE = re.compile(
    r"(?i:je m'appelle|je me nomme|moi c'est|c'est|ici|de la part de|au nom de)\s+"
    rf"(?:(?i:monsieur|madame|mademoiselle|mme|m\.)\s+)?(?P<name>{_NAME}(?:\s+{_NAME})?)"
)
_CIVILITY_RE = re.compile(rf"(?i:monsieur|madame|mademoiselle|mme)\s+(?P<name>{_NAME}(?:\s+{_NAME})?)")
_APPAREIL_RE = re.compile(rf"(?P<name>{_NAME})\s+(?i:à|a)\s+(?i:l'appareil)")
_LEXICON_RE = re.compile(r"(?<![\w-])(?:" + "|".join(sorted(map(re.escape, FIRST_NAMES | LAST_NAMES), key=len, reverse=True)) + r")(?![\w-])")


@dataclass
class MaskResult:
    text: str
    counts: dict[str, int]


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def mask_pii(text: str) -> MaskResult:
    text = clean(text)
    spans: list[tuple[int, int, str]] = []

    def add(start: int, end: int, kind: str) -> None:
        if start < end and all(end <= s or start >= e for s, e, _ in spans):
            spans.append((start, end, kind))

    for m in _EMAIL_RE.finditer(text):
        add(m.start(), m.end(), "email")
    for m in _IBAN_RE.finditer(text):
        add(m.start(), m.end(), "iban")
    for m in _CARD_RE.finditer(text):
        if _luhn_ok(re.sub(r"\D", "", m.group(0))):
            add(m.start(), m.end(), "card")
    for m in _PHONE_RE.finditer(text):
        add(m.start(), m.end(), "phone")
    for m in _ADDRESS_RE.finditer(text):
        add(m.start(), m.end(), "address")
    for rx in (_INTRO_RE, _CIVILITY_RE, _APPAREIL_RE):
        for m in rx.finditer(text):
            add(m.start("name"), m.end("name"), "name")
    for m in _LEXICON_RE.finditer(text):
        add(m.start(), m.end(), "name")

    counts = dict.fromkeys(CATEGORIES, 0)
    out = text
    for start, end, kind in sorted(spans, reverse=True):
        out = out[:start] + TAGS[kind] + out[end:]
        counts[kind] += 1
    return MaskResult(out, counts)


def pseudonymize(kind: str, value: str, key: bytes | None = None) -> str:
    """Identifiant stable et non réversible sans la clé (HMAC-SHA256 tronqué)."""
    digest = hmac.new(key or pseudo_key(), f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()
    return f"{kind}_{digest[:20]}"
