"""Banc d'évaluation : compare trois systèmes sur la partie test du corpus.

- « sans IA » : ce que le CRM contient aujourd'hui, c'est-à-dire les notes manuelles des
  agents, passées dans l'extracteur par règles (l'appel lui-même n'est pas analysé) ;
- « règles » : le pipeline complet avec le NLU par mots-clés ;
- « modèle » : le pipeline complet avec le NLU appris (bayésien naïf entraîné sur la partie
  apprentissage, jamais sur la partie test).
Mesures : intention, entités (F1), erreurs critiques, complétude, validité du contrat,
signalement de la faible confiance, erreurs qui atteindraient le CRM après garde-fous,
accord du scoring avec les experts, lien probabilité de conversion / conversion observée,
robustesse au bruit ASR simulé. Chaque critère d'acceptation est comparé à sa cible.
"""

from __future__ import annotations

import random
import statistics
import time
from dataclasses import dataclass

from canon_appels.config import DEFAULT_THRESHOLDS, EVAL_SEED, EVAL_TEST_RATIO, NOISE_LEVELS
from canon_appels.contract import validation_errors
from canon_appels.corpus import GoldCall
from canon_appels.domain import Domain
from canon_appels.evaluation import metrics as M
from canon_appels.models import Segment
from canon_appels.pii import mask_pii
from canon_appels.pipeline import Pipeline
from canon_appels.stages.asr import ReferenceTranscriptAsr
from canon_appels.stages.nlu import NaiveBayesNlu, RulesNlu, features, train_naive_bayes
from canon_appels.writeback import CrmRecord, plan_write_back

SYSTEMS = ("sans_ia", "regles", "modele")
SYSTEM_LABELS = {"sans_ia": "Sans IA (notes d'agent)", "regles": "Règles", "modele": "Modèle appris"}


@dataclass
class Prediction:
    gold: GoldCall
    contract: dict | None  # None pour la baseline « sans IA »
    intent: str
    entities: list[dict]  # {type, role, normalized}
    seconds: float = 0.0


def split(calls: list[GoldCall], test_ratio: float = EVAL_TEST_RATIO, seed: int = EVAL_SEED):
    ordered = sorted(calls, key=lambda gc: gc.call_id)
    random.Random(seed).shuffle(ordered)
    n_test = round(len(ordered) * test_ratio)
    return ordered[n_test:], ordered[:n_test]


def train_model_nlu(train: list[GoldCall], domain: Domain) -> NaiveBayesNlu:
    usable = [gc for gc in train if gc.analyzable]
    docs = [features([Segment(s.index, s.start_ms, s.end_ms, s.speaker, mask_pii(s.text).text, s.confidence)
                      for s in gc.call.segments]) for gc in usable]
    return NaiveBayesNlu(domain, train_naive_bayes(docs, [gc.primary_intent for gc in usable]))


def _entities(contract: dict) -> list[dict]:
    return [{"type": e["type"], "role": e["role"], "normalized": e["normalized_value"]} for e in contract["nlu"]["entities"]]


def run_pipeline(pipeline: Pipeline, calls: list[GoldCall]) -> list[Prediction]:
    preds = []
    for gc in calls:
        t = time.perf_counter()
        contract = pipeline.analyze(gc.call)
        preds.append(Prediction(gc, contract, contract["nlu"]["primary_intent"], _entities(contract),
                                time.perf_counter() - t))
    return preds


def run_without_ai(calls: list[GoldCall], domain: Domain) -> list[Prediction]:
    rules = RulesNlu(domain)
    preds = []
    for gc in calls:
        if gc.agent_notes.strip():
            nlu = rules.analyze([Segment(0, 0, 0, "client", gc.agent_notes, 0.98)], gc.call.started_at.date())
            entities = [{"type": e.type, "role": e.role, "normalized": e.normalized_value} for e in nlu.entities]
            preds.append(Prediction(gc, None, nlu.primary_intent, entities))
        else:
            preds.append(Prediction(gc, None, domain.fallback_intent, []))
    return preds


# -- métriques


def _writable(domain: Domain) -> set[tuple[str, str | None]]:
    return {(f.entity, f.role) for f in domain.crm_fields if f.critical}


def _crm_keys(domain: Domain) -> set[tuple[str, str | None]]:
    return {(f.entity, f.role) for f in domain.crm_fields}


def nlu_metrics(preds: list[Prediction], domain: Domain) -> dict:
    scored = [p for p in preds if p.gold.analyzable]
    gold_e, pred_e = [p.gold.entities for p in scored], [p.entities for p in scored]
    keys = _crm_keys(domain)
    crm_gold = crm_found = 0
    for p in scored:
        for g in p.gold.entities:
            if (g["type"], g["role"]) in keys:
                crm_gold += 1
                crm_found += any(e["type"] == g["type"] and e["role"] == g["role"] and M.values_equal(e["normalized"], g["normalized"])
                                 for e in p.entities)
    return {
        "n": len(scored),
        "intent": M.classification([p.gold.primary_intent for p in scored], [p.intent for p in scored], domain.intents),
        "entities": M.entity_scores(gold_e, pred_e),
        "critical": M.critical_errors(gold_e, pred_e, tuple(domain.critical_types), _writable(domain)),
        "crm_field_recall": crm_found / crm_gold if crm_gold else None,
    }


def _complete(contract: dict) -> bool:
    s = contract["summary"]
    return (contract["nlu"]["status"] == "ok" and s["status"] == "ok" and bool(s["customer_need"]) and bool(s["bullets"])
            and bool(s["next_steps"]) and len(contract["scoring"]["factors"]) >= 2)


def _has_critical_error(p: Prediction, domain: Domain) -> bool:
    return bool(M.critical_errors([p.gold.entities], [p.entities], tuple(domain.critical_types), _writable(domain))["wrong"])


def written_errors(preds: list[Prediction], domain: Domain) -> dict:
    """Simule le write-back sur une fiche vide : combien de valeurs critiques fausses atteindraient le CRM."""
    by_field = {f.field: f for f in domain.crm_fields}
    written = wrong = auto = 0
    analyzable = [p for p in preds if p.gold.analyzable]
    for p in analyzable:
        plan = plan_write_back(p.contract, CrmRecord(), domain, DEFAULT_THRESHOLDS)
        auto += plan.decision == "write"
        gold = {(g["type"], g["role"]): g["normalized"] for g in p.gold.entities}
        for name, value in plan.inject.items():
            f = by_field[name]
            if not f.critical:
                continue
            written += 1
            wrong += not ((f.entity, f.role) in gold and M.values_equal(gold[(f.entity, f.role)], value))
    return {"written": written, "wrong": wrong, "error_rate": wrong / written if written else None,
            "auto_write_rate": auto / len(analyzable) if analyzable else None}


def contract_metrics(preds: list[Prediction], domain: Domain) -> dict:
    analyzable = [p for p in preds if p.gold.analyzable and p.contract["guardrails"]["analyzable"]]
    low = [p for p in preds if p.contract["guardrails"]["low_confidence"]]
    flagged_ok = [p for p in low if p.contract["guardrails"]["low_confidence_reasons"]
                  and p.contract["guardrails"]["recommended_action"] in ("human_review", "reprocess", "discard")]
    with_error = [p for p in analyzable if _has_critical_error(p, domain)]
    caught = [p for p in with_error if p.contract["guardrails"]["low_confidence"]]
    unanalyzable_gold = [p for p in preds if not p.gold.analyzable]
    return {
        "n": len(preds),
        "valid": sum(not validation_errors(p.contract, domain) for p in preds) / len(preds) if preds else None,
        "completeness": sum(_complete(p.contract) for p in analyzable) / len(analyzable) if analyzable else None,
        "low_confidence_rate": len(low) / len(preds) if preds else None,
        "low_confidence_flagged": len(flagged_ok) / len(low) if low else 1.0,
        "errors_caught": len(caught) / len(with_error) if with_error else None,
        "calls_with_critical_error": len(with_error),
        "unanalyzable_detected": (sum(not p.contract["guardrails"]["analyzable"] for p in unanalyzable_gold)
                                  / len(unanalyzable_gold)) if unanalyzable_gold else None,
        "outcome_accuracy": (sum(p.contract["summary"]["call_outcome"] == p.gold.outcome for p in analyzable)
                             / len(analyzable)) if analyzable else None,
        "sentiment_accuracy": (sum(p.contract["nlu"]["sentiment"] == p.gold.sentiment for p in analyzable)
                               / len(analyzable)) if analyzable else None,
        "written": written_errors(preds, domain),
    }


def scoring_metrics(preds: list[Prediction], domain: Domain) -> dict:
    scored = [p for p in preds if p.gold.analyzable and len(p.gold.expert_scores) >= 2]
    model = [p.contract["scoring"]["priority_score"] for p in scored]
    experts = [statistics.mean(p.gold.expert_scores) for p in scored]
    e1 = [p.gold.expert_scores[0] for p in scored]
    e2 = [p.gold.expert_scores[1] for p in scored]
    labels = list(range(5))
    sales = [p for p in preds if p.gold.analyzable and p.gold.primary_intent in domain.sales_intents and p.gold.converted is not None]
    probs = [p.contract["scoring"]["conversion_probability"] for p in sales]
    converted = [bool(p.gold.converted) for p in sales]
    buckets = M.bucket_rates(probs, converted)
    return {
        "n": len(scored),
        "kappa_model_vs_experts": M.cohen_kappa(M.score_bins(model), M.score_bins(experts), "quadratic", labels),
        "kappa_inter_experts": M.cohen_kappa(M.score_bins(e1), M.score_bins(e2), "quadratic", labels),
        "spearman_model_vs_experts": M.spearman(model, experts),
        "conversion": {
            "n": len(sales),
            "auc": M.roc_auc(probs, converted),
            "brier": M.brier(probs, converted),
            "buckets": buckets,
            "spearman_buckets": M.spearman([b["score_max"] for b in buckets], [b["rate"] for b in buckets]),
        },
    }


def robustness(model_nlu: NaiveBayesNlu, test: list[GoldCall], domain: Domain) -> list[dict]:
    rows = []
    for level in NOISE_LEVELS:
        asr = ReferenceTranscriptAsr(noise_wer=level, seed=EVAL_SEED)
        preds = run_pipeline(Pipeline(domain, asr=asr, nlu=model_nlu), test)
        nlu = nlu_metrics(preds, domain)
        ct = contract_metrics(preds, domain)
        wers = [p.contract["transcription"]["word_error_rate_estimated"] for p in preds
                if p.contract["transcription"]["word_error_rate_estimated"] is not None]
        rows.append({
            "noise_wer": level,
            "measured_wer": statistics.mean(wers) if wers else 0.0,
            "intent_accuracy": nlu["intent"]["accuracy"],
            "critical_error_rate": nlu["critical"]["error_rate"],
            "critical_miss_rate": nlu["critical"]["miss_rate"],
            "low_confidence_rate": ct["low_confidence_rate"],
            "auto_write_rate": ct["written"]["auto_write_rate"],
            "written_critical_error_rate": ct["written"]["error_rate"],
            "written_values": ct["written"]["written"],
        })
    return rows


TARGETS = (
    ("completeness", "Complétude des champs obligatoires (appels analysables)", "≥ 95 %", lambda v: v >= 0.95),
    ("critical_error_rate", "Erreurs critiques sur dates, lieux, montants", "≤ 5 %", lambda v: v <= 0.05),
    ("low_confidence_flagged", "Faibles confiances signalées avec une action", "100 %", lambda v: v >= 1.0),
    ("valid", "Validité du contrat (schéma + pack métier)", "100 %", lambda v: v >= 1.0),
    ("written_error_20", "Erreurs critiques écrites dans le CRM à 20 % de WER simulé", "≤ 5 %", lambda v: v <= 0.05),
)


def acceptance(results: dict) -> list[dict]:
    m = results["systems"]["modele"]
    noisy = next((r for r in results["robustness"] if abs(r["noise_wer"] - 0.2) < 1e-9), {})
    values = {
        "completeness": m["contract"]["completeness"],
        "critical_error_rate": m["nlu"]["critical"]["error_rate"],
        "low_confidence_flagged": m["contract"]["low_confidence_flagged"],
        "valid": m["contract"]["valid"],
        "written_error_20": noisy.get("written_critical_error_rate"),
    }
    rows = []
    for key, label, target, ok in TARGETS:
        value = values[key]
        rows.append({"key": key, "label": label, "target": target, "value": value,
                     "met": None if value is None else bool(ok(value))})
    return rows


def evaluate(calls: list[GoldCall], domain: Domain) -> dict:
    train, test = split(calls)
    model_nlu = train_model_nlu(train, domain)
    preds = {
        "sans_ia": run_without_ai(test, domain),
        "regles": run_pipeline(Pipeline(domain), test),
        "modele": run_pipeline(Pipeline(domain, nlu=model_nlu), test),
    }
    systems = {}
    for name, items in preds.items():
        entry = {"nlu": nlu_metrics(items, domain)}
        if name != "sans_ia":
            entry["contract"] = contract_metrics(items, domain)
            entry["scoring"] = scoring_metrics(items, domain)
        systems[name] = entry
    by_difficulty = {}
    for difficulty in sorted({p.gold.difficulty for p in preds["modele"]}):
        subset = {name: [p for p in items if p.gold.difficulty == difficulty] for name, items in preds.items()}
        by_difficulty[difficulty] = {name: nlu_metrics(items, domain)["intent"]["accuracy"] for name, items in subset.items()}
        by_difficulty[difficulty]["n"] = len(subset["modele"])
    results = {
        "corpus": {"calls": len(calls), "train": len(train), "test": len(test)},
        "models": {"nlu": model_nlu.engine},
        "systems": systems,
        "by_difficulty": by_difficulty,
        "robustness": robustness(model_nlu, test, domain),
    }
    results["acceptance"] = acceptance(results)
    return results
