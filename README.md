# Canon d'analyse d'appels commerciaux

Pipeline de référence, générique et anonymisé, pour transformer un appel téléphonique commercial en données structurées et contrôlées pour un CRM :

transcription → masquage des données personnelles → compréhension (intentions, entités) → résumé structuré → scoring explicable → garde-fous → écriture contrôlée dans le CRM.

Ce dépôt est le canon de code public d'un prototype réalisé par PRAGMA (YourCall) dans le cadre du programme « Test before invest » (WP3) de l'EDIH Corsica.ai. Il en reprend la structure, les interfaces, le contrat de sortie, la méthode d'évaluation et les modèles de suivi. Il ne contient aucune donnée, configuration ni règle métier du client : le métier est représenté par une entreprise fictive, « Exemple Location ».

## Contenu

| Composant | Emplacement |
|---|---|
| Squelette du pipeline : structure, interfaces des étapes, orchestration, replis | [`src/canon_appels/`](src/canon_appels) — [`interfaces.py`](src/canon_appels/interfaces.py), [`pipeline.py`](src/canon_appels/pipeline.py), [`stages/`](src/canon_appels/stages) |
| Contrat de sortie JSON (schéma, exemples, règles du write-back) | [`contracts/`](contracts), [`docs/contrat-de-sortie.md`](docs/contrat-de-sortie.md), [`writeback.py`](src/canon_appels/writeback.py) |
| Évaluation et benchmark sur données synthétiques | [`src/canon_appels/evaluation/`](src/canon_appels/evaluation), [`synth.py`](src/canon_appels/synth.py), [`reports/`](reports), [`docs/evaluation.md`](docs/evaluation.md) |
| Modèles de journaux, de suivi et de versioning | [`templates/`](templates), [`contracts/audit-event.v1.schema.json`](contracts/audit-event.v1.schema.json) |
| Pack métier d'exemple (vocabulaire, lexiques, pondérations) | [`domain/exemple-location.json`](domain/exemple-location.json) |

Architecture et points d'extension : [`docs/architecture.md`](docs/architecture.md).

## Démarrage

Prérequis : [uv](https://docs.astral.sh/uv/) (installe Python 3.12). Aucune clé d'API, aucun service externe.

```bash
uv sync
```

```bash
uv run canon-appels synth
```

```bash
uv run canon-appels eval
```

```bash
uv run canon-appels analyze --limit 20
```

```bash
uv run pytest
```

- `synth` régénère le corpus synthétique (240 appels annotés, graine fixe).
- `eval` compare trois systèmes (sans IA, règles, modèle appris), mesure la robustesse et la performance, et écrit [`reports/rapport-evaluation.md`](reports/rapport-evaluation.md).
- `analyze` produit les contrats de sortie, simule le write-back CRM et écrit le journal d'audit dans `out/`.
- `validate` et `audit-check` vérifient des contrats ou des journaux existants.

## Résultats de référence (corpus synthétique)

Extraits du [rapport d'évaluation](reports/rapport-evaluation.md), sur 96 appels de test :

| | Sans IA (notes d'agent) | Règles | Modèle appris |
|---|---|---|---|
| Intention principale juste | 34 % | 89 % | 96 % |
| … sur les formulations indirectes | 26 % | 70 % | 100 % |
| Champs CRM correctement renseignés | 9 % | 98 % | 98 % |
| Erreurs critiques (dates, lieux, montants) | 12 % | 2,1 % | 2,4 % |

- **Contrat** : 100 % des contrats sont valides et toutes les faibles confiances sont signalées avec une action.
- **Garde-fous** : les 8 appels contenant une valeur critique fausse sont tous passés en validation humaine ; aucune des 257 valeurs critiques écrites dans le CRM n'est fausse.
- **Robustesse** : avec 20 % d'erreurs de transcription simulées, 24 % des valeurs critiques extraites sont fausses, mais seulement 3 % de celles qui atteignent le CRM (cible : 5 %). Les garde-fous retiennent les valeurs douteuses ; en contrepartie, moins de champs sont remplis automatiquement.
- **Scoring** : accord avec la moyenne de deux experts κ = 0,93, pour un accord de 0,84 entre les deux experts.

Ces chiffres valident la chaîne et la méthode sur des données fictives, générées à partir de gabarits ; ils ne mesurent pas la performance sur de vrais appels. Pour cela, il faut labelliser des appels réels au même format et relancer `canon-appels eval` (voir [`docs/evaluation.md`](docs/evaluation.md)).

## Adapter le canon

- **Brancher un moteur réel** (reconnaissance vocale, LLM, scoring appris) : implémenter le protocole de l'étape dans [`interfaces.py`](src/canon_appels/interfaces.py) et le passer à `Pipeline`. L'implémentation de référence reste le repli, et une étape en échec est signalée dans le contrat.
- **Changer de métier** : écrire un pack métier ([`domain/`](domain)) avec ses intentions, entités, lexiques et champs CRM. Le code ne contient aucun vocabulaire métier.
- **Changer un seuil ou un composant** : c'est une nouvelle version, à évaluer et à tracer avec les [modèles de versioning](templates).

## Ce que ce dépôt ne contient pas

Aucune donnée client, aucun enregistrement ni transcription réels, aucun secret, aucune configuration de production, aucune règle ou pondération propre à une entreprise réelle. Il ne contient pas non plus de moteur de reconnaissance vocale, d'appel à un LLM, de CRM ou d'interface utilisateur : ce sont des points d'extension.

## Fiches de référence

- Fiche modèle du classifieur appris : [`docs/model-card.md`](docs/model-card.md)
- Fiche de données du corpus synthétique : [`docs/datasheet.md`](docs/datasheet.md)
- Citer ce dépôt : [`CITATION.cff`](CITATION.cff)

## Financement

Ce dépôt fait partie du [canon de code public de l'EDIH Corsica.ai](https://github.com/EDIHCorsica-ai/canon) (livrable D3.5).

This project has received funding from the European Union's Digital Europe Programme under grant agreement No. 101083367. It is also co-financed by the European Union through the European Regional Development Fund (ERDF) and the Collectivité de Corse.

*Funded by the European Union. Views and opinions expressed are however those of the author(s) only and do not necessarily reflect those of the European Union. Neither the European Union nor the granting authority can be held responsible for them.*

## Licence

[Apache 2.0](LICENSE), © 2026 PRAGMA (YourCall). Voir aussi [`NOTICE`](NOTICE).

---

## English summary

Reference pipeline for turning sales phone calls into structured, guarded CRM data: transcription, PII masking, intent and entity extraction, structured summary, explainable scoring, guardrails, controlled CRM write-back. It is the public code canon of a prototype built by PRAGMA (YourCall) for the EDIH Corsica.ai "Test before invest" programme (WP3). It is generic and anonymised: the business domain is a fictional car-rental company, and no client data, configuration or business rule is included.

It contains:

- the pipeline skeleton: stage interfaces, orchestration and fallbacks;
- the versioned JSON output contract, with its write-back rules;
- evaluation and benchmark scripts on synthetic data, comparing a no-AI baseline, a rules baseline and a learned model, plus noise robustness, latency and cost;
- audit-log, tracking and versioning templates.

Run `uv sync` then `uv run canon-appels eval`. The documentation is in French. Licensed under Apache 2.0.
