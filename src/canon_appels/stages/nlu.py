"""Compréhension (NLU) : intentions, entités, sentiment.

Deux implémentations de référence, comparées par l'évaluation :
- `RulesNlu` : mots-clés pondérés du pack métier, sans apprentissage. C'est la baseline
  « règles », et le repli de toute autre implémentation ;
- `NaiveBayesNlu` : classifieur bayésien naïf multinomial (mots et paires de mots) appris
  sur la partie apprentissage du corpus, pour illustrer l'évaluation d'un composant appris
  face aux baselines. Écrit sans dépendance pour rester lisible et auditable.
Les entités viennent de l'extracteur par règles dans les deux cas. Un NLU par LLM s'ajoute
en implémentant `interfaces.NluEngine`.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from datetime import date

from canon_appels.config import RULES_VERSION
from canon_appels.domain import Domain
from canon_appels.models import NluResult, Segment
from canon_appels.stages.entities import extract_entities
from canon_appels.text import content_tokens, fold

AGENT_WEIGHT = 0.4  # une formulation de l'agent compte moins que celle du client
BASELINE_FALLBACK = 0.8  # score plancher de l'intention de repli
SECONDARY_MIN = 1.5
SECONDARY_RATIO = 0.4

POSITIVE_CUES = (("merci beaucoup", 0.8), ("parfait", 1.0), ("super", 1.0), ("genial", 1.2), ("tres bien", 0.6),
                 ("impeccable", 1.2), ("excellent", 1.2), ("ravi", 1.2), ("ravie", 1.2), ("c est gentil", 0.8))
NEGATIVE_CUES = (("inadmissible", 2.0), ("scandaleux", 2.0), ("inacceptable", 2.0), ("pas normal", 1.5),
                 ("pas content", 1.5), ("pas contente", 1.5), ("decu", 1.5), ("decue", 1.5), ("furieux", 2.0),
                 ("furieuse", 2.0), ("honteux", 2.0), ("n importe quoi", 1.5), ("trop cher", 0.8), ("inquiet", 0.8),
                 ("inquiete", 0.8), ("en colere", 1.5))


def _hits(folded: str, pattern: re.Pattern[str], cap: int = 2) -> int:
    return min(len(pattern.findall(folded)), cap)


def _texts(segments: list[Segment]) -> tuple[str, str]:
    client = fold(" ".join(s.text for s in segments if s.speaker != "agent"))
    agent = fold(" ".join(s.text for s in segments if s.speaker == "agent"))
    return client, agent


def intent_scores(segments: list[Segment], domain: Domain) -> dict[str, float]:
    client, agent = _texts(segments)
    scores = dict.fromkeys(domain.intents, 0.0)
    for intent, cues in domain.intent_cues.items():
        for pattern, weight in cues:
            scores[intent] += weight * (_hits(client, pattern) + AGENT_WEIGHT * _hits(agent, pattern))
    for intent, cues in domain.negative_cues.items():
        for pattern, weight in cues:
            scores[intent] -= weight * _hits(client, pattern)
    return {k: max(0.0, v) for k, v in scores.items()}


def rank_intents(scores: dict[str, float], domain: Domain) -> list[tuple[str, float]]:
    adjusted = dict(scores)
    adjusted[domain.fallback_intent] = max(adjusted[domain.fallback_intent], BASELINE_FALLBACK)
    exps = {k: math.exp(min(v, 30.0)) for k, v in adjusted.items()}
    total = sum(exps.values())
    ordered = sorted(((k, v / total) for k, v in exps.items()), key=lambda kv: -kv[1])
    top, top_p = ordered[0]
    selected = [(top, round(top_p, 3))]
    for intent, p in ordered[1:]:
        if scores[intent] >= SECONDARY_MIN and scores[intent] >= SECONDARY_RATIO * adjusted[top]:
            selected.append((intent, round(p, 3)))
    return selected


def sentiment(segments: list[Segment]) -> tuple[str, float]:
    client, _ = _texts(segments)
    count = lambda phrase: len(re.findall(rf"(?<![a-z]){re.escape(phrase)}(?![a-z])", client))  # noqa: E731
    pos = sum(w * min(count(p), 2) for p, w in POSITIVE_CUES)
    neg = sum(w * min(count(p), 3) for p, w in NEGATIVE_CUES)
    if neg >= 1.5 and neg > pos:
        label = "negative"
    elif pos >= 1.5 and pos - neg > 0.5:
        label = "positive"
    else:
        return "neutral", 0.6
    return label, round(0.55 + min(0.4, 0.1 * abs(pos - neg)), 3)


class RulesNlu:
    method = "rules"
    engine = f"nlu-{RULES_VERSION}"

    def __init__(self, domain: Domain):
        self.domain = domain

    def analyze(self, segments: list[Segment], ref: date) -> NluResult:
        ranked = rank_intents(intent_scores(segments, self.domain), self.domain)
        return _result(self, segments, ref, ranked, self.domain)


def _result(nlu, segments: list[Segment], ref: date, ranked: list[tuple[str, float]], domain: Domain) -> NluResult:
    primary, confidence = ranked[0]
    entities, conflicts = extract_entities(segments, ref, primary, domain)
    label, s_conf = sentiment(segments)
    return NluResult("ok", nlu.method, nlu.engine, primary, confidence, ranked, entities, label, s_conf, conflicts)


# -- composant appris : bayésien naïf multinomial


def features(segments: list[Segment]) -> list[str]:
    """Mots et paires de mots du client et de l'agent (préfixés), texte masqué et replié."""
    out: list[str] = []
    for s in segments:
        who = "a" if s.speaker == "agent" else "c"
        toks = [t for t in content_tokens(s.text) if not t.isdigit()]
        out += [f"{who}:{t}" for t in toks]
        out += [f"{who}:{a}_{b}" for a, b in zip(toks, toks[1:], strict=False)]
    return out


class NaiveBayesClassifier:
    def __init__(self, labels: list[str], log_prior: dict[str, float], counts: dict[str, dict[str, int]],
                 totals: dict[str, int], vocabulary: int, alpha: float = 1.0):
        self.labels = labels
        self.log_prior = log_prior
        self.counts = counts
        self.totals = totals
        self.vocabulary = vocabulary
        self.alpha = alpha

    def predict_proba(self, feats: list[str]) -> dict[str, float]:
        bag = Counter(feats)
        logits = {}
        for label in self.labels:
            denom = math.log(self.totals[label] + self.alpha * self.vocabulary)
            counts = self.counts[label]
            logits[label] = self.log_prior[label] + sum(
                n * (math.log(counts.get(f, 0) + self.alpha) - denom) for f, n in bag.items()
            )
        # Le bayésien naïf est trop sûr de lui : température proportionnelle à la longueur du document.
        temperature = max(1.0, math.sqrt(len(feats)) / 2)
        top = max(logits.values())
        exps = {k: math.exp((v - top) / temperature) for k, v in logits.items()}
        total = sum(exps.values())
        return {k: v / total for k, v in exps.items()}

    def to_json(self) -> dict:
        return {"labels": self.labels, "log_prior": self.log_prior, "counts": self.counts, "totals": self.totals,
                "vocabulary": self.vocabulary, "alpha": self.alpha}

    @property
    def version(self) -> str:
        payload = json.dumps(self.to_json(), sort_keys=True).encode()
        return hashlib.sha256(payload).hexdigest()[:10]


def train_naive_bayes(docs: list[list[str]], labels: list[str], alpha: float = 1.0) -> NaiveBayesClassifier:
    classes = sorted(set(labels))
    counts: dict[str, Counter] = {c: Counter() for c in classes}
    for feats, label in zip(docs, labels, strict=True):
        counts[label].update(feats)
    vocabulary = len({f for c in counts.values() for f in c})
    n = len(labels)
    log_prior = {c: math.log(labels.count(c) / n) for c in classes}
    return NaiveBayesClassifier(classes, log_prior, {c: dict(v) for c, v in counts.items()},
                                {c: sum(v.values()) for c, v in counts.items()}, vocabulary, alpha)


class NaiveBayesNlu:
    method = "ml"

    def __init__(self, domain: Domain, model: NaiveBayesClassifier):
        self.domain = domain
        self.model = model
        self.engine = f"nlu-naive-bayes-1.0.0+{model.version}"

    def analyze(self, segments: list[Segment], ref: date) -> NluResult:
        probs = self.model.predict_proba(features(segments))
        ordered = sorted(probs.items(), key=lambda kv: -kv[1])
        ranked = [(ordered[0][0], round(ordered[0][1], 3))]
        ranked += [(k, round(p, 3)) for k, p in ordered[1:] if p >= 0.25]
        return _result(self, segments, ref, ranked, self.domain)
