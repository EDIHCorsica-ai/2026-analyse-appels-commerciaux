# Journal des versions — <nom du pipeline>

Format : une section par version publiée, la plus récente en haut. Numérotation `MAJEUR.MINEUR.CORRECTIF` : majeur = contrat de sortie incompatible (nouveau fichier de schéma) ; mineur = composant, seuil ou pack métier modifié ; correctif = correction sans effet attendu sur les résultats.

## [X.Y.Z] — AAAA-MM-JJ

### Composants

| Composant | Avant | Après |
|---|---|---|
| asr | | |
| nlu | | |
| summary | | |
| scoring | | |
| rules | | |
| pii_masking | | |
| domain | | |

### Seuils

- overall : … → …
- critical_entity : … → …
- field : … → …

### Changements

- Ajouté : …
- Modifié : …
- Corrigé : …
- Retiré : …

### Évaluation

- Run : `eval-AAAA-MM-JJ-NN` (ligne correspondante dans `registre-evaluations.csv`)
- Corpus : nom, version, empreinte
- Résultats clés comparés à la version précédente : intention juste, erreurs critiques, complétude, erreurs écrites à 20 % de WER, latence p95.

### Décision

- Mise en service : oui / non, date, validée par (rôle).
- Fiche de version : lien vers la `fiche-version.md` remplie.
