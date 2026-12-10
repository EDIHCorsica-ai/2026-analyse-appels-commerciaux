# Fiche modèle — classifieur d'intentions (`NaiveBayesNlu`)

Fiche établie selon le modèle « Model Cards for Model Reporting » (Mitchell et al., 2019).

## Détails du modèle

- **Type** : classifieur bayésien naïf multinomial, lissage de Laplace (α = 1), caractéristiques = mots et paires de mots du client et de l'agent, après normalisation.
- **Implémentation** : [`src/canon_appels/stages/nlu.py`](../src/canon_appels/stages/nlu.py), sans dépendance externe, sérialisable en JSON.
- **Auteur** : PRAGMA (YourCall), dans le cadre du programme « Test before invest » (WP3) de l'EDIH Corsica.ai.
- **Version** : canon 1.0.0. L'empreinte du modèle figure dans chaque rapport d'évaluation.
- **Licence** : Apache 2.0.

## Usage prévu

- Illustrer l'évaluation d'un composant appris face à deux références (sans IA, règles) dans une chaîne d'analyse d'appels commerciaux.
- Point de départ pour un réentraînement sur des appels réels labellisés d'une autre organisation.

**Hors périmètre** : usage en production tel quel ; décision automatique sur une personne. Toute valeur critique douteuse passe en validation humaine (garde-fous).

## Données d'entraînement et d'évaluation

Corpus entièrement synthétique (voir [`datasheet.md`](datasheet.md)) : 240 appels fictifs, partition déterministe 60 / 40 → 144 appels d'apprentissage, 96 de test. Le modèle n'est jamais évalué sur un appel vu à l'entraînement. **Aucune donnée réelle n'a servi à l'entraîner** ; aucun poids appris sur les données d'un bénéficiaire n'est publié.

## Résultats (corpus synthétique, 96 appels de test)

| | Sans IA | Règles | Modèle appris |
|---|---|---|---|
| Intention principale juste | 34 % | 89 % | 96 % |
| … sur les formulations indirectes | 26 % | 70 % | 100 % |

Détail complet : [`reports/rapport-evaluation.md`](../reports/rapport-evaluation.md).

Ces chiffres valident la chaîne et la méthode sur des données fictives générées à partir de gabarits ; **ils ne mesurent pas la performance sur de vrais appels**. Les résultats du prototype réel sont présentés dans le livrable D3.4 de l'EDIH Corsica.ai.

## Limites

- Vocabulaire limité aux gabarits du générateur : sur des appels réels, la performance sera plus faible tant que le modèle n'est pas réentraîné.
- Français uniquement ; sensible aux erreurs de transcription (voir la section Robustesse du rapport).
- Six intentions d'un métier fictif (location de véhicules) : changer de métier impose un nouveau pack métier et un nouvel entraînement.

## Considérations éthiques

Les données personnelles sont masquées avant la compréhension ; le scoring est explicable ; les faibles confiances sont signalées avec une action. Un réentraînement sur des appels réels exige leur pseudonymisation et une base légale au titre du RGPD.
