# Évaluation et benchmark

## Question évaluée

Peut-on transformer automatiquement des appels commerciaux en données structurées et fiables pour un CRM, avec assez de garde-fous pour que les erreurs n'y soient pas écrites ? L'évaluation compare la chaîne à deux références et mesure ce qui atteindrait réellement le CRM.

```bash
uv run canon-appels eval        # rapport : reports/rapport-evaluation.md (+ .json)
uv run canon-appels bench       # performance seule
```

## Corpus

**Synthétique** (`canon-appels synth`, graine fixe) : 240 appels fictifs annotés, générés par [`synth.py`](../src/canon_appels/synth.py). Six intentions, appels entrants et sortants, avec des cas difficiles :

| Type d'appel | Ce qu'il teste |
|---|---|
| Formulation indirecte | Demande sans les mots-clés des règles (« il me faudrait une voiture pour nos vacances ») |
| Deux intentions dans la même demande | Prix et réservation dans la même phrase |
| Le client corrige une date | Deux valeurs pour la même date : conflit, validation humaine attendue |
| Retour exprimé en durée | « À partir du 12, pour une semaine » : omission attendue de l'extracteur par règles |
| Départ relatif | « Samedi prochain » : valeur juste mais confiance plus faible, champ retenu pour validation |
| L'agent évoque une autre agence | Lieu mentionné qui n'est pas celui du client : piège pour l'attribution des rôles |
| Appel inexploitable | Trop court : aucun résultat ne doit être inventé |

La vérité terrain découle du scénario de chaque appel, jamais du pipeline : intention principale et secondaires, entités normalisées avec leur rôle, issue, sentiment, scores de priorité de deux « experts » (avec un bruit propre à chacun), conversion observée. Les notes d'agent simulent la saisie manuelle actuelle : courtes, abrégées, souvent vides.

**Vérité terrain réelle** : même format JSONL, un appel par ligne :

```json
{"call_id": "…", "direction": "inbound", "started_at": "2026-06-14T10:20:00+02:00", "duration_seconds": 95,
 "result": "answered", "agent_key": "…", "customer_key": "…", "context": {"previous_calls": 0, "lead_status": null},
 "segments": [{"speaker": "agent", "text": "…", "start_ms": 0, "end_ms": 3200}],
 "labels": {"primary_intent": "reservation", "intents": ["reservation"],
            "entities": [{"type": "date", "role": "pickup", "normalized": "2026-07-12"}],
            "outcome": "devis_envoye", "sentiment": "neutral", "expert_scores": [70, 75], "converted": true},
 "agent_notes": "…"}
```

Procédure : labelliser 100 à 200 appels réels pseudonymisés en double annotation ([`templates/suivi-labellisation.csv`](../templates/suivi-labellisation.csv)), arbitrer les désaccords, mesurer l'accord inter-annotateurs, exporter au format ci-dessus, puis `canon-appels eval --corpus chemin.jsonl`. Le rapport est régénéré sur cette base ; consigner l'exécution dans [`templates/registre-evaluations.csv`](../templates/registre-evaluations.csv).

## Systèmes comparés

| Système | Ce qu'il représente |
|---|---|
| Sans IA | Ce que le CRM contient aujourd'hui : les notes manuelles des agents, passées dans l'extracteur par règles |
| Règles | Chaîne complète, NLU par mots-clés du pack métier |
| Modèle appris | Chaîne complète, classifieur bayésien naïf entraîné sur la partie apprentissage |

Partition déterministe 60 / 40 (graine `EVAL_SEED`) : le modèle n'est jamais évalué sur des appels vus à l'entraînement. Le rapport indique l'empreinte SHA-256 du corpus et les versions de chaque composant, ce qui rend chaque chiffre reproductible.

## Métriques

| Métrique | Définition |
|---|---|
| Intention juste, F1 macro | Intention principale prédite = vérité terrain, sur les appels analysables |
| F1 des entités | Appariement exact type + rôle + valeur normalisée (montants à 0,5 € près) |
| Champs CRM correctement renseignés | Part des valeurs attendues dans les champs CRM qui sont extraites justes |
| Erreurs critiques | Valeurs fausses de dates, lieux, montants / valeurs extraites. Une valeur sans fondement pour un champ CRM compte comme erreur. |
| Omissions critiques | Valeurs attendues non extraites (elles laissent le CRM vide sans le corrompre) |
| Complétude | Appels analysables dont NLU, résumé et scoring sont complets |
| Faibles confiances signalées | Part des faibles confiances qui portent une raison et une action |
| Erreurs repérées par les garde-fous | Part des appels contenant une erreur critique qui passent en faible confiance |
| Erreurs critiques écrites | Simulation du write-back sur une fiche vide : valeurs critiques fausses réellement écrites / valeurs écrites |
| Accord du scoring | Kappa pondéré quadratique (5 classes) entre le score et la moyenne des experts, comparé à l'accord entre experts ; Spearman |
| Conversion | AUC, score de Brier et taux de conversion par quintile de la probabilité estimée (appels commerciaux) |

## Robustesse

Le canon n'embarque pas de moteur de reconnaissance vocale. La robustesse se mesure donc en dégradant les transcriptions jusqu'à un taux d'erreur cible (0, 10, 20, 30 %) :

- substitutions, dont chiffres et mots de nombres, qui produisent les erreurs critiques les plus coûteuses ;
- suppressions et insertions d'hésitations ;
- une confiance de segment qui baisse avec les erreurs, mais imparfaitement, comme celle d'un vrai moteur.

Pour chaque niveau, le rapport donne les erreurs critiques brutes, la part en faible confiance, la part écrite automatiquement et les erreurs qui atteindraient le CRM. Le critère clé : à 20 % de WER, au plus 5 % de valeurs critiques fausses écrites.

## Benchmark

Latence par étape et totale (p50, p95), débit et coût par minute d'audio, sur la partie test répétée trois fois, comparés aux cibles de [`config.py`](../src/canon_appels/config.py) (latence post-appel ≤ 120 s, coût ≤ 0,20 € par minute). Le profil de référence mesure la chaîne elle-même ; une fois un moteur ASR ou LLM branché, ce sont ses latences et son coût qui dominent, mesurés de la même façon.

## Limites

Les résultats du rapport fourni portent sur un corpus synthétique : ils valident la chaîne, les garde-fous et la méthode, pas la performance sur de vrais appels (accents, bruit, chevauchements, hors-sujet). Seule une vérité terrain labellisée rend les chiffres probants.
