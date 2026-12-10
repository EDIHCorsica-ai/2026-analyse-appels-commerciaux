# Architecture

## Chaîne de traitement

```
appel (audio ou transcription)
  │
  ├─ 1. ASR ................ segments horodatés + confiance          interfaces.AsrEngine
  ├─ 2. Diarisation ........ agent / client / tiers                  interfaces.Diarizer
  ├─ 3. Masquage PII ....... noms, téléphones, e-mails, adresses…    pii.mask_pii   (tout ce qui suit ne voit que du texte masqué)
  ├─ 4. NLU ................ intentions, entités typées avec rôle    interfaces.NluEngine
  ├─ 5. Résumé structuré ... besoin, contraintes, manques, issue     interfaces.Summarizer
  ├─ 6. Scoring ............ priorité 0–100 + facteurs, action       interfaces.Scorer
  ├─ 7. Garde-fous ......... confiance globale, raisons, action      guardrails.py
  │
  ▼
contrat de sortie JSON (validé : schéma + pack métier)  ──►  CRM : write-back contrôlé champ par champ (writeback.py)
                          │
                          └──►  journal d'audit JSONL (audit.py) : versions, décisions, latences, sans texte
```

Chaque étape est chronométrée (`versioning.latency_ms`) et identifiée par une version (`versioning.components`). Un contrat qui ne valide pas est un bug du pipeline : il lève une erreur et n'est jamais transmis.

## Modules

| Module | Rôle |
|---|---|
| `interfaces.py` | Protocoles des étapes : ce qu'un moteur réel doit implémenter |
| `models.py` | Objets échangés entre étapes (segments, résultats d'étape, entrée d'appel) |
| `pipeline.py` | Orchestration, chronométrage, replis, construction et validation du contrat |
| `stages/asr.py` | ASR de référence (transcription fournie) et simulation de bruit pour les tests de robustesse |
| `stages/diarization.py` | Locuteurs fournis, ou heuristique d'alternance |
| `stages/entities.py` | Extraction d'entités par règles, attribution des rôles, concordances et conflits |
| `stages/nlu.py` | NLU par règles (baseline et repli) et classifieur bayésien naïf (composant appris) |
| `stages/summary.py` | Résumé structuré par gabarit, construit à partir des entités normalisées |
| `stages/scoring.py` | Scoring explicable, pondérations lues dans le pack métier |
| `guardrails.py` | Analysabilité, confiance globale, raisons de faible confiance, action recommandée |
| `writeback.py` | Règles du write-back CRM (référence, indépendante du CRM) |
| `contract.py` | Construction du contrat, validation schéma + vocabulaire métier |
| `audit.py` | Journal d'audit JSONL et sa validation |
| `pii.py` | Masquage des données personnelles, pseudonymisation HMAC des identifiants |
| `normalize/` | Normalisation du français : dates (« du 12 au 19 juillet », « samedi prochain »), montants (« trois cent vingt euros »), nombres |
| `domain.py` | Chargement du pack métier |
| `synth.py`, `corpus.py` | Corpus synthétique annoté ; chargement d'un corpus (synthétique ou vérité terrain) |
| `evaluation/` | Métriques, banc d'évaluation, benchmark, rapport |
| `cli.py` | Commande `canon-appels` |

## Brancher un moteur réel

Une étape réelle implémente le protocole correspondant et se passe au pipeline. Exemple d'ASR (squelette) :

```python
from canon_appels.interfaces import AsrEngine
from canon_appels.models import AsrResult, CallInput, Segment
from canon_appels.pipeline import Pipeline


class MonAsr:
    engine = "mon-asr-2.1.0"  # reporté dans versioning.components.asr

    def transcribe(self, call: CallInput) -> AsrResult:
        segments = [...]  # appel au moteur : segments horodatés, confiance par segment
        return AsrResult(segments, "ok", self.engine, asr_confidence=0.91, wer_estimated=0.12,
                         audio_seconds=93.0, speakers_assigned=True)


pipeline = Pipeline(asr=MonAsr())
contract = pipeline.analyze(call)
```

Même principe pour un NLU ou un résumé par LLM (`method = "llm"`), ou un scoring appris (`method = "model"`, en gardant 2 à 5 facteurs explicatifs). Si un moteur branché lève une exception, le pipeline utilise l'implémentation de référence de l'étape et le signale (`versioning.degraded_stages`, raison `stage_degraded`) : le résultat reste exploitable mais passe en validation humaine. Le coût d'un moteur payant se déclare en euros par minute d'audio (`config.EUR_PER_AUDIO_MINUTE`), ce qui alimente `versioning.cost` et le benchmark.

Les choix de moteurs, de modèles et de seuils sont des constantes de code, versionnées avec les résultats ; aucune variable d'environnement ne change le comportement du pipeline. Seule la clé de pseudonymisation (`CANON_PSEUDO_KEY`) vient de l'environnement, parce que c'est un secret.

## Pack métier

Le code ne contient aucun vocabulaire métier. Le fichier [`domain/exemple-location.json`](../domain/exemple-location.json) décrit une entreprise fictive de location de véhicules :

| Clé | Contenu |
|---|---|
| `intents`, `intent_cues`, `negative_cues` | Intentions (dont celles à visée commerciale) et mots-clés pondérés de la baseline règles |
| `entity_types`, `role_cues`, `ordered_roles`, `speaker_default_roles` | Types d'entités, criticité, rôles autorisés et indices d'attribution |
| `places`, `vehicle_categories`, `reference_pattern` | Lexiques normalisés (codes + alias) et format des références |
| `outcomes`, `outcome_cues`, `default_outcome` | Issues d'appel et leur détection |
| `required_information`, `information_labels` | Informations attendues par intention (résumé, qualité du lead) |
| `crm_fields`, `date_order` | Correspondance entité → champ CRM, cohérence des dates |
| `lead_statuses`, `final_statuses`, `scoring`, `next_best_actions` | Statuts, pondérations du score, prochaines actions |

Adapter le canon à une autre activité (assurance, immobilier, maintenance…) : écrire un nouveau pack, générer ou labelliser un corpus avec ses codes, puis relancer l'évaluation. Le schéma du contrat ne change pas : ses vocabulaires sont des codes vérifiés contre le pack.

## Données personnelles

- Le masquage a lieu juste après la diarisation : NLU, résumé, scoring et contrat ne voient que du texte masqué. Seul le nombre de masquages par catégorie sort (`transcription.pii_masked_counts`).
- Les identifiants (appel, lead, agent) sont pseudonymisés par HMAC dès l'entrée ; sans la clé, ils ne sont pas réversibles.
- Le résumé est construit à partir des entités normalisées, jamais à partir du texte : il ne peut pas reprendre une donnée personnelle.
- Le journal d'audit ne contient ni texte d'appel ni donnée personnelle (vérifié par les tests).

## Ce que le canon ne contient pas

Ni moteur de reconnaissance vocale, ni appel à un LLM, ni CRM, ni interface utilisateur, ni donnée réelle. Ce sont des points d'extension : le canon fixe les interfaces, le contrat, les garde-fous et la méthode d'évaluation qui les encadrent.
