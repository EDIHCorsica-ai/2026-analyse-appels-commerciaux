"""Configuration du pipeline : chemins, versions, seuils et cibles.

Les composants actifs et les seuils sont des constantes de code, versionnées avec les
résultats : on ne change pas de moteur par variable d'environnement. Changer un composant
ou un seuil, c'est publier une nouvelle version (voir templates/registre-versions.csv).
Seule la clé de pseudonymisation vient de l'environnement, parce que c'est un secret.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from canon_appels import __version__

PIPELINE_VERSION = __version__

REPO_DIR = Path(__file__).resolve().parents[2]
CALL_ANALYSIS_SCHEMA = REPO_DIR / "contracts" / "call-analysis.v1.schema.json"
AUDIT_EVENT_SCHEMA = REPO_DIR / "contracts" / "audit-event.v1.schema.json"
DOMAIN_PATH = REPO_DIR / "domain" / "exemple-location.json"
SYNTHETIC_CORPUS = REPO_DIR / "data" / "synthetic" / "calls.jsonl"
REPORTS_DIR = REPO_DIR / "reports"
OUTPUT_DIR = REPO_DIR / "out"  # contrats et journaux produits localement, non versionnés

TIMEZONE = "Europe/Paris"
LANGUAGE = "fr-FR"

# Versions des composants sans modèle appris (reportées dans versioning.components).
RULES_VERSION = "rules-fr-1.0.0"
PII_VERSION = "pii-fr-1.0.0"


@dataclass(frozen=True)
class Thresholds:
    """Seuils de confiance du write-back ; le CRM peut transmettre ses propres valeurs."""

    overall: float = 0.75
    critical_entity: float = 0.80
    field: float = 0.70


DEFAULT_THRESHOLDS = Thresholds()

# Un appel n'est pas analysable au-delà de ce WER estimé, ou en deçà de ces volumes.
MAX_ANALYZABLE_WER = 0.40
HIGH_WER = 0.25
MIN_ANALYZABLE_WORDS = 8
MIN_ANALYZABLE_SECONDS = 5

# Coût de traitement : le profil de référence tourne en local (0 € par minute d'audio).
# Un moteur payant (ASR ou LLM en API) déclare son propre coût par minute.
EUR_PER_AUDIO_MINUTE = 0.0

# Cibles vérifiées par le benchmark (à adapter au contexte d'industrialisation).
TARGET_LATENCY_MS = 120_000  # traitement post-appel d'un appel court
TARGET_EUR_PER_AUDIO_MINUTE = 0.20

# Évaluation : partition apprentissage / test déterministe, niveaux de bruit ASR simulé.
EVAL_SEED = 7
EVAL_TEST_RATIO = 0.4
NOISE_LEVELS = (0.0, 0.1, 0.2, 0.3)

DEFAULT_PSEUDO_KEY = "cle-de-demonstration-a-remplacer"


def pseudo_key() -> bytes:
    """Clé HMAC de pseudonymisation. En production, jamais la valeur par défaut."""
    return os.environ.get("CANON_PSEUDO_KEY", DEFAULT_PSEUDO_KEY).encode()
