# Rapport d'évaluation — canon d'analyse d'appels

Généré le 2026-11-03 20:29 UTC · pipeline 1.0.0 · pack métier exemple-location-1.0.0 · NLU appris `nlu-naive-bayes-1.0.0+72f6fb1c43`

Corpus : `calls.jsonl` (empreinte 2d189c2548ec), 240 appels **synthétiques** ; apprentissage 144, test 96. Toutes les mesures ci-dessous portent sur la partie test.

> Ces chiffres valident la chaîne et la méthode d'évaluation sur des données fictives. Ils ne disent rien de la performance sur de vrais appels : pour cela, remplacer le corpus par une vérité terrain labellisée (même format, voir docs/evaluation.md) et relancer `canon-appels eval`.

## Critères d'acceptation

| Critère | Cible | Mesure | Atteint |
|---|---|---|---|
| Complétude des champs obligatoires (appels analysables) | ≥ 95 % | 100,0 % | oui |
| Erreurs critiques sur dates, lieux, montants | ≤ 5 % | 2,4 % | oui |
| Faibles confiances signalées avec une action | 100 % | 100,0 % | oui |
| Validité du contrat (schéma + pack métier) | 100 % | 100,0 % | oui |
| Erreurs critiques écrites dans le CRM à 20 % de WER simulé | ≤ 5 % | 3,0 % | oui |
| Latence de traitement p95 (hors moteur ASR) | ≤ 120 s | 3,9 ms | oui |
| Coût par minute d'audio | ≤ 0,20 € | 0,00 € | oui |

## Comparaison aux baselines

| Indicateur | Sans IA (notes d'agent) | Règles | Modèle appris |
|---|---|---|---|
| Intention principale juste | 34,1 % | 89,0 % | 95,6 % |
| F1 macro des intentions | 0,40 | 0,89 | 0,97 |
| F1 des entités (type, rôle, valeur) | 0,15 | 0,98 | 0,98 |
| Champs CRM correctement renseignés | 8,7 % | 98,3 % | 98,3 % |
| Erreurs critiques (valeurs fausses / extraites) | 12,1 % | 2,1 % | 2,4 % |
| Omissions critiques | 98,2 % | 2,1 % | 2,1 % |

Intention juste par type d'appel :

| Type d'appel | Appels | Sans IA (notes d'agent) | Règles | Modèle appris |
|---|---|---|---|---|
| Deux intentions dans la même demande | 2 | 0,0 % | 50,0 % | 100,0 % |
| L'agent évoque une autre agence | 4 | 50,0 % | 50,0 % | 75,0 % |
| Le client corrige une date | 4 | 0,0 % | 100,0 % | 100,0 % |
| Départ relatif (« samedi prochain ») | 2 | 0,0 % | 100,0 % | 100,0 % |
| Retour exprimé en durée (« pour une semaine ») | 3 | 0,0 % | 100,0 % | 100,0 % |
| Formulation indirecte (sans les mots-clés des règles) | 23 | 26,1 % | 69,6 % | 100,0 % |
| Appel inexploitable | 5 | — | — | — |
| Standard | 53 | 43,4 % | 100,0 % | 94,3 % |

## Contrat, garde-fous et write-back (modèle appris)

| Indicateur | Valeur |
|---|---|
| Contrats valides (schéma + pack métier) | 100,0 % |
| Complétude des champs obligatoires | 100,0 % |
| Appels en faible confiance | 13,5 % |
| Faibles confiances signalées avec raison et action | 100,0 % |
| Appels avec erreur critique repérés par les garde-fous | 100,0 % (8 appels concernés) |
| Appels inexploitables détectés comme tels | 100,0 % |
| Écriture automatique (décision write) | 91,2 % |
| Valeurs critiques écrites dans le CRM | 257 |
| … dont fausses | 0,0 % |
| Issue de l'appel juste | 100,0 % |
| Sentiment juste | 100,0 % |

## Entités par type (modèle appris)

| Type | Précision | Rappel | F1 | Effectif |
|---|---|---|---|---|
| date | 0,97 | 0,94 | 0,95 | 121 |
| lieu | 0,96 | 1,00 | 0,98 | 108 |
| montant | 1,00 | 1,00 | 1,00 | 100 |
| passagers | 1,00 | 1,00 | 1,00 | 32 |
| reference | 1,00 | 1,00 | 1,00 | 31 |
| vehicule | 1,00 | 1,00 | 1,00 | 52 |

## Robustesse au bruit de transcription (modèle appris)

Bruit ASR simulé (substitutions, dont chiffres et mots de nombres, suppressions, hésitations), confiance des segments dégradée en conséquence. « Écrites » : valeurs critiques qui passeraient les garde-fous et le write-back.

| WER cible | WER mesuré | Intention juste | Erreurs critiques (brutes) | Faible confiance | Écriture auto | Erreurs critiques écrites |
|---|---|---|---|---|---|---|
| 0 % | 0,0 % | 95,6 % | 2,4 % | 13,5 % | 91,2 % | 0,0 % (257 valeurs) |
| 10 % | 9,0 % | 93,4 % | 10,7 % | 11,5 % | 93,4 % | 2,0 % (102 valeurs) |
| 20 % | 18,0 % | 93,4 % | 24,3 % | 20,8 % | 83,5 % | 3,0 % (33 valeurs) |
| 30 % | 26,1 % | 90,1 % | 32,5 % | 68,8 % | 33,0 % | 0,0 % (6 valeurs) |

## Scoring (modèle appris)

- Accord avec la moyenne de deux experts (kappa pondéré quadratique, 5 classes) : 0,93 (accord entre experts : 0,84) ; Spearman : 0,96.
- Probabilité de conversion estimée vs conversion observée (65 appels commerciaux) : AUC 0,90, Brier 0,105, Spearman sur les quintiles 0,95.

| Quintile | Probabilité estimée | Appels | Conversion observée |
|---|---|---|---|
| 1 | 0,17 – 0,38 | 13 | 15,4 % |
| 2 | 0,73 – 0,79 | 13 | 76,9 % |
| 3 | 0,79 – 0,89 | 13 | 76,9 % |
| 4 | 0,89 – 0,96 | 13 | 100,0 % |
| 5 | 0,96 – 0,98 | 13 | 100,0 % |

## Performance

96 appels × 3 passages, Python 3.12.13, macOS-26.5.2-arm64-arm-64bit.

| Étape | p50 (ms) | p95 (ms) |
|---|---|---|
| asr | 0,0 | 0,0 |
| diarization | 0,0 | 0,0 |
| nlu | 1,0 | 2,0 |
| summary | 0,0 | 0,0 |
| scoring | 0,0 | 0,0 |
| total | 2,9 | 3,9 |

Débit : 388 appels par seconde sur un cœur. Coût : 0,00 € par minute d'audio (profil local, sans moteur ASR ni LLM payant).

## Limites

- Corpus synthétique : formulations générées à partir de gabarits, sans bruit réel, accents, chevauchements ni hors-sujet. Les scores sont donc optimistes ; seule une vérité terrain labellisée les rend probants.
- Pas de moteur de reconnaissance vocale dans le canon : la robustesse est mesurée sur un bruit simulé.
- Les scores « experts » et la conversion sont simulés à partir du scénario de chaque appel.
