# Contrat de sortie IA

Schéma : [`contracts/call-analysis.v1.schema.json`](../contracts/call-analysis.v1.schema.json) (JSON Schema 2020-12, version `1.0.0`). Exemples produits par le canon : [`contracts/exemples/`](../contracts/exemples/) (appel écrit dans le CRM, appel à valider, appel inexploitable).

Le contrat est la seule sortie du pipeline et la base de toute écriture dans le CRM. Il est validé deux fois : par le schéma (structure, types, bornes, invariants), puis par le pack métier (intentions, types et rôles d'entités, issues, actions, statuts connus). Le CRM le revalide à la réception et refuse tout objet non conforme.

## Rubriques

| Rubrique | Contenu |
|---|---|
| `metadata` | Identifiants pseudonymisés (appel, lead, agent), direction, canal, langue, horodatages, durée, source |
| `transcription` | Texte masqué, segments horodatés (début, fin, locuteur, texte, confiance), confiance ASR, WER estimé, compteurs de masquage, `diarization` (méthode, confiance, tours client / opérateur / tiers) |
| `nlu` | Intention principale et intentions secondaires avec confiance, entités (type, rôle, valeur brute, valeur normalisée, confiance, criticité, segment), sentiment |
| `summary` | Besoin du client, contraintes, informations manquantes, étapes suivantes, issue de l'appel, 1 à 5 puces |
| `scoring` | Score de priorisation 0–100, 2 à 5 facteurs signés (points ajoutés ou retirés), qualité du lead, probabilité de conversion, qualité de résolution, prochaine action, statut suggéré |
| `guardrails` | Appel analysable ou non, confiance globale, faible confiance et raisons codifiées, action recommandée, synthèse des entités critiques, seuils appliqués |
| `versioning` | Version du pipeline et de chaque composant (dont le pack métier), mode de traitement, étapes dégradées, latences par étape, coût estimé |
| `crm_write_back` | Décision du CRM : `write`, `attach_only` ou `none`, champs écrits, champs retenus avec leur raison, justification, horodatage |

## Invariants

- `transcription.pii_masked` vaut toujours `true` ; aucun champ inconnu n'est accepté (`additionalProperties: false`).
- Confiances dans [0, 1] ; score de priorisation entier de 0 à 100 ; 2 à 5 facteurs explicatifs.
- Un appel non analysable produit quand même un contrat valide : `guardrails.analyzable = false`, aucune entité, résumé « non analysable », action `discard` ou `reprocess`, décision `none`.
- Toute faible confiance porte au moins une raison et une action recommandée.

## Raisons de faible confiance

| Code | Signification |
|---|---|
| `asr_low_confidence` | Confiance de transcription sous 0,70 |
| `high_estimated_wer` | Taux d'erreur estimé au-dessus de 25 % (non analysable au-delà de 40 %) |
| `diarization_failed` | Locuteurs non identifiés |
| `intent_ambiguous` | Intention peu sûre ou trop proche de la suivante |
| `critical_entity_low_confidence` | Date, lieu ou montant sous le seuil des entités critiques |
| `critical_entity_conflict` | Deux valeurs différentes pour un même rôle critique (ex. le client corrige une date) |
| `summary_incomplete` | Résumé partiel |
| `stage_degraded` | Une étape a basculé sur son repli |
| `audio_too_short` | Trop peu de contenu pour analyser |
| `not_analyzable` | Appel inexploitable : rien n'est déduit |
| `overall_below_threshold` | Confiance globale sous le seuil (la composante la plus faible est donnée dans le détail) |

## Write-back contrôlé

Le pipeline propose ; le CRM décide, champ par champ ([`writeback.py`](../src/canon_appels/writeback.py)) :

1. Appel non analysable, ou sans lead associé : `none`, aucune écriture, analyse conservée.
2. Faible confiance, confiance globale sous le seuil, ou revue recommandée : `attach_only`. L'analyse est jointe à la fiche et les champs IA informatifs sont marqués « à valider ». Aucun champ de la demande n'est modifié et chaque champ proposé est listé avec sa raison.
3. Sinon `write` : un champ n'est écrit que si
   - son entité atteint le seuil (0,80 pour les types critiques, 0,70 sinon) ;
   - la valeur se normalise (code d'agence connu, date valide, montant plausible) ;
   - la valeur ne contredit pas une autre valeur de l'appel ;
   - elle ne remplace pas une valeur saisie par un utilisateur ou importée ;
   - les dates restent cohérentes (la date de fin n'est pas antérieure à celle de début, la date de début n'est pas antérieure à l'appel).

Le statut du lead n'est jamais modifié par l'IA : il est seulement suggéré, et jamais pour un lead en statut final.

## Critères d'acceptation

| Critère | Cible | Mesure |
|---|---|---|
| Complétude des champs obligatoires sur les appels analysables | ≥ 95 % | `canon-appels eval` |
| Erreurs critiques sur dates, lieux, montants | ≤ 5 % | Valeurs fausses / valeurs extraites, sur un échantillon labellisé |
| Faibles confiances signalées avec une action recommandée | 100 % | Évaluation et invariants du schéma |
| Validité du contrat | 100 % | Validation de chaque contrat (pipeline) et rejet côté CRM |
| Erreurs critiques écrites dans le CRM à 20 % de WER simulé | ≤ 5 % | Simulation du write-back après garde-fous |

## Évolution

Toute modification incompatible du contrat incrémente la version majeure et crée un nouveau fichier de schéma (`call-analysis.v2.schema.json`). Les versions de chaque composant (`versioning.components`) rattachent chaque résultat au modèle, aux règles, au masquage et au pack métier qui l'ont produit ; elles sont reprises dans le journal d'audit et dans [`templates/registre-versions.csv`](../templates/registre-versions.csv).
