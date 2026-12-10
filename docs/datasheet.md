# Fiche de données — corpus synthétique d'appels

Fiche établie selon le modèle « Datasheets for Datasets » (Gebru et al., 2021).

## Motivation

Permettre d'exécuter, de tester et d'évaluer la chaîne d'analyse d'appels sans aucune donnée réelle, afin de publier le canon sans exposer les données du bénéficiaire du prototype d'origine.

## Composition

- **Fichier** : [`data/synthetic/calls.jsonl`](../data/synthetic/calls.jsonl), un appel par ligne.
- **Taille** : 240 appels fictifs annotés ; 144 pour l'apprentissage, 96 pour le test (partition déterministe 60 / 40).
- **Contenu de chaque appel** : métadonnées (sens, date, durée, issue), segments de dialogue horodatés par locuteur, notes d'agent simulées, et vérité terrain (intention principale et secondaires, entités normalisées avec leur rôle, issue, sentiment, scores de priorité de deux « experts », conversion observée).
- **Intentions** : six intentions d'une entreprise fictive de location de véhicules, « Exemple Location ».
- **Cas difficiles volontaires** : formulations indirectes, deux intentions, correction de date, durée au lieu d'une date, dates relatives, autre agence évoquée, appels inexploitables.

## Collecte

Aucune collecte : le corpus est généré par [`synth.py`](../src/canon_appels/synth.py) à partir de scénarios tirés au hasard avec une graine fixe. La vérité terrain découle du scénario, jamais du pipeline évalué.

## Données personnelles

Aucune. Personnes, numéros (plage réservée à la fiction 06 39 98 xx xx), adresses e-mail (example.com), références et entreprise sont inventés.

## Usages

- Recommandés : tests, démonstration, comparaison de méthodes, formation.
- Déconseillés : toute conclusion sur la performance réelle de la chaîne ; pour cela, labelliser des appels réels au même format (voir [`evaluation.md`](evaluation.md)).

## Régénération et maintenance

`uv run canon-appels synth` régénère le corpus à l'identique (options `--n`, `--seed`, `--out`). Maintenu avec le dépôt ; toute modification du générateur est une nouvelle version.

## Licence

Apache 2.0, comme le reste du dépôt.
