# Modèles de journaux, de suivi et de versioning

Ces modèles accompagnent le pipeline : ils servent à tracer ce qui a tourné, avec quelle version, avec quel résultat, et qui a validé. Les CSV s'ouvrent dans un tableur (séparateur virgule, UTF-8). Les lignes déjà présentes sont des exemples tirés du canon : remplacez-les par les vôtres.

| Fichier | Rôle | Qui le remplit | Quand |
|---|---|---|---|
| [`journal-audit.exemple.jsonl`](journal-audit.exemple.jsonl) | Journal d'audit des décisions automatisées, une ligne JSON par événement (analyse, écriture CRM, revue humaine). Format : [`contracts/audit-event.v1.schema.json`](../contracts/audit-event.v1.schema.json). | Le pipeline et le CRM, automatiquement | À chaque appel |
| [`registre-versions.csv`](registre-versions.csv) | Registre des versions de chaque composant (ASR, NLU, résumé, scoring, règles, masquage, pack métier, seuils). | Équipe technique | À chaque changement de composant |
| [`CHANGELOG.modele.md`](CHANGELOG.modele.md) | Journal des versions du pipeline, lisible par tous. | Équipe technique | À chaque version publiée |
| [`fiche-version.md`](fiche-version.md) | Fiche de mise en service d'une version : ce qui change, résultats comparés à la version précédente, risques, décision. | Technique, validée par le responsable métier | Avant chaque mise en service |
| [`registre-evaluations.csv`](registre-evaluations.csv) | Une ligne par exécution de `canon-appels eval` : corpus, versions, métriques clés, critères atteints, décision. | Équipe technique | À chaque évaluation |
| [`suivi-labellisation.csv`](suivi-labellisation.csv) | Suivi de la constitution d'une vérité terrain sur appels réels (double annotation, accord, arbitrage). | Annotateurs, arbitre | Pendant la labellisation |
| [`registre-revues-humaines.csv`](registre-revues-humaines.csv) | Suivi des analyses envoyées en validation humaine (faible confiance) et de leur traitement. | Agents, managers | En continu |
| [`registre-incidents.md`](registre-incidents.md) | Incidents, dérives (qualité, saisonnalité, biais) et actions correctives. | Équipe technique, managers | Dès qu'un écart est constaté |

## Règles communes

- **Jamais de donnée personnelle** dans ces registres : identifiants pseudonymisés uniquement (`call_…`, `lead_…`, `agent_…`), jamais de nom, numéro, texte d'appel.
- **Une version = un identifiant** : chaque contrat de sortie porte `versioning.components`, chaque ligne d'audit aussi ; les registres reprennent les mêmes identifiants, ce qui permet de relier une décision à la version qui l'a produite.
- **Un changement de composant ou de seuil passe par une évaluation** : nouvelle ligne dans `registre-evaluations.csv`, comparaison avec la version en service dans `fiche-version.md`, puis mise à jour de `registre-versions.csv`.
- **Rétention** : le journal d'audit se conserve selon la politique de l'organisation (proposition : 12 mois) ; les registres pendant la durée de vie du système.

## Vérifier un journal d'audit

```bash
uv run canon-appels audit-check chemin/vers/audit.jsonl
```
