# Journal des versions

Format décrit dans [`templates/CHANGELOG.modele.md`](templates/CHANGELOG.modele.md).

## Publication dans le canon EDIH Corsica.ai — 2026-12-10

- Ajout, à la publication dans le canon EDIH Corsica.ai, de la section Financement, du fichier `CITATION.cff`, de la fiche modèle (`docs/model-card.md`) et de la fiche de données (`docs/datasheet.md`). Le code n'est pas modifié.

## [1.0.0] — 2026-11-03

Première version publique du canon.

### Composants

| Composant | Version |
|---|---|
| asr | reference-transcript-1.0.0 (transcription fournie, bruit simulé pour les tests) |
| diarization | diarization-reference-heuristic-1.0.0 |
| nlu | nlu-rules-fr-1.0.0 (baseline et repli) ; nlu-naive-bayes-1.0.0 (composant appris) |
| summary | summary-template-fr-1.0.0 |
| scoring | scoring-heuristic-1.0.0 |
| rules | rules-fr-1.0.0 |
| pii_masking | pii-fr-1.0.0 |
| domain | exemple-location-1.0.0 |
| contrat de sortie | call-analysis 1.0.0 ; audit-event 1.0.0 |

### Seuils

overall 0,75 · critical_entity 0,80 · field 0,70.

### Évaluation

Run `eval-2026-11-03-01` (voir [`templates/registre-evaluations.csv`](templates/registre-evaluations.csv)) : 5 critères d'acceptation sur 5 atteints sur le corpus synthétique ([rapport](reports/rapport-evaluation.md)).
