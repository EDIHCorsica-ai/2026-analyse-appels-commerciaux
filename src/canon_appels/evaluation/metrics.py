"""Métriques d'évaluation, implémentées sans dépendance pour rester
auditables : WER/CER, précision/rappel/F1, kappa de Cohen (pondéré), Spearman, AUC."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence

from canon_appels.text import tokens


def _edit_distance(a: Sequence, b: Sequence) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, y in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y))
        prev = cur
    return prev[-1]


def wer_tokens(text: str) -> list[str]:
    """Tokens normalisés pour le WER : minuscules, sans accents ni ponctuation, nombres en chiffres
    (« quatre cent quatre-vingts » = « 480 »), comme le normaliseur standard de Whisper."""
    from canon_appels.normalize.numbers import NUMBER_WORDS, parse_number_tokens

    toks = [t for t in tokens(text) if t not in ("euh", "heu", "hum")]
    out: list[str] = []
    i = 0
    while i < len(toks):
        if toks[i] in NUMBER_WORDS and toks[i] not in ("un", "une"):
            value, consumed = parse_number_tokens(toks, i)
            if value is not None and consumed:
                out.append(str(value))
                i += consumed
                continue
        out.append(toks[i])
        i += 1
    return out


def wer(reference: str, hypothesis: str) -> float:
    ref, hyp = wer_tokens(reference), wer_tokens(hypothesis)
    return _edit_distance(ref, hyp) / len(ref) if ref else float(bool(hyp))


def corpus_wer(pairs: Iterable[tuple[str, str]]) -> float:
    errors = total = 0
    for ref, hyp in pairs:
        r, h = wer_tokens(ref), wer_tokens(hyp)
        errors += _edit_distance(r, h)
        total += len(r)
    return errors / total if total else 0.0


def cer(reference: str, hypothesis: str) -> float:
    ref, hyp = " ".join(tokens(reference)), " ".join(tokens(hypothesis))
    return _edit_distance(ref, hyp) / len(ref) if ref else float(bool(hyp))


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"precision": p, "recall": r, "f1": f, "support": tp + fn}


def classification(gold: list[str], pred: list[str], labels: Sequence[str]) -> dict:
    per_class = {}
    for label in labels:
        tp = sum(g == label and p == label for g, p in zip(gold, pred, strict=True))
        fp = sum(g != label and p == label for g, p in zip(gold, pred, strict=True))
        fn = sum(g == label and p != label for g, p in zip(gold, pred, strict=True))
        per_class[label] = prf(tp, fp, fn)
    present = [lab for lab in labels if per_class[lab]["support"]]
    macro_f1 = sum(per_class[lab]["f1"] or 0.0 for lab in present) / len(present) if present else None
    macro_recall = sum(per_class[lab]["recall"] or 0.0 for lab in present) / len(present) if present else None
    accuracy = sum(g == p for g, p in zip(gold, pred, strict=True)) / len(gold) if gold else None
    return {"accuracy": accuracy, "macro_f1": macro_f1, "macro_recall": macro_recall, "per_class": per_class, "n": len(gold)}


def multilabel_micro(gold: list[set[str]], pred: list[set[str]]) -> dict:
    tp = sum(len(g & p) for g, p in zip(gold, pred, strict=True))
    fp = sum(len(p - g) for g, p in zip(gold, pred, strict=True))
    fn = sum(len(g - p) for g, p in zip(gold, pred, strict=True))
    return prf(tp, fp, fn)


def values_equal(a: object, b: object) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(float(a) - float(b)) < 0.5
    return str(a).strip().lower() == str(b).strip().lower()


def entity_scores(gold: list[list[dict]], pred: list[list[dict]], strict_roles: bool = True) -> dict:
    """F1 par type d'entité ; un appariement exige type (+ rôle) et valeur normalisée identiques."""
    counts: dict[str, Counter] = {}
    for g_list, p_list in zip(gold, pred, strict=True):
        remaining = list(g_list)
        for p in p_list:
            c = counts.setdefault(p["type"], Counter())
            match = next(
                (g for g in remaining if g["type"] == p["type"] and (not strict_roles or g["role"] == p["role"])
                 and values_equal(g["normalized"], p["normalized"])),
                None,
            )
            if match is not None:
                c["tp"] += 1
                remaining.remove(match)
            else:
                c["fp"] += 1
        for g in remaining:
            counts.setdefault(g["type"], Counter())["fn"] += 1
    per_type = {t: prf(c["tp"], c["fp"], c["fn"]) for t, c in sorted(counts.items())}
    tot = Counter()
    for c in counts.values():
        tot.update(c)
    return {"per_type": per_type, "micro": prf(tot["tp"], tot["fp"], tot["fn"])}


def critical_errors(gold: list[list[dict]], pred: list[list[dict]], types=("date", "lieu", "montant"),
                    writable: set[tuple[str, str | None]] | None = None) -> dict:
    """Erreurs critiques : valeur fausse pour un (type, rôle) critique.

    Une valeur extraite pour un (type, rôle) absent de la vérité terrain compte aussi comme
    erreur quand ce couple alimente un champ CRM (`writable`) : elle y serait écrite sans
    fondement. Les omissions sont comptées à part : elles ne corrompent pas le CRM, elles le
    laissent vide.
    """
    writable = writable or set()
    predicted = wrong = missed = gold_total = 0
    for g_list, p_list in zip(gold, pred, strict=True):
        g_map = {(g["type"], g["role"]): g["normalized"] for g in g_list if g["type"] in types}
        # Chaque valeur extraite compte : deux valeurs pour un même rôle, dont une fausse, font une erreur.
        p_items = [((p["type"], p["role"]), p["normalized"]) for p in p_list if p["type"] in types]
        gold_total += len(g_map)
        for key, value in p_items:
            predicted += 1
            if key in g_map:
                wrong += not values_equal(g_map[key], value)
            elif key in writable:
                wrong += 1  # valeur qui serait écrite dans un champ CRM sans fondement
        found = {key for key, _ in p_items}
        missed += sum(1 for key in g_map if key not in found)
    return {
        "predicted": predicted,
        "wrong": wrong,
        "error_rate": wrong / predicted if predicted else None,
        "missed": missed,
        "miss_rate": missed / gold_total if gold_total else None,
    }


def cohen_kappa(a: Sequence, b: Sequence, weights: str | None = None, labels: Sequence | None = None) -> float | None:
    if not a:
        return None
    labels = list(labels) if labels is not None else sorted(set(a) | set(b))
    idx = {lab: i for i, lab in enumerate(labels)}
    k = len(labels)
    if k < 2:
        return None
    observed = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b, strict=True):
        observed[idx[x]][idx[y]] += 1
    n = len(a)
    row = [sum(r) for r in observed]
    col = [sum(observed[i][j] for i in range(k)) for j in range(k)]

    def w(i: int, j: int) -> float:
        if weights == "quadratic":
            return ((i - j) / (k - 1)) ** 2
        if weights == "linear":
            return abs(i - j) / (k - 1)
        return 0.0 if i == j else 1.0

    num = sum(w(i, j) * observed[i][j] for i in range(k) for j in range(k)) / n
    den = sum(w(i, j) * row[i] * col[j] for i in range(k) for j in range(k)) / (n * n)
    return 1 - num / den if den else None


def score_bins(values: Sequence[float], edges=(20, 40, 60, 80)) -> list[int]:
    return [sum(v >= e for e in edges) for v in values]


def _ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def pearson(x: Sequence[float], y: Sequence[float]) -> float | None:
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sx = math.sqrt(sum((v - mx) ** 2 for v in x))
    sy = math.sqrt(sum((v - my) ** 2 for v in y))
    if not sx or not sy:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(x, y, strict=True)) / (sx * sy)


def spearman(x: Sequence[float], y: Sequence[float]) -> float | None:
    return pearson(_ranks(x), _ranks(y))


def roc_auc(scores: Sequence[float], labels: Sequence[bool]) -> float | None:
    pos = [s for s, lab in zip(scores, labels, strict=True) if lab]
    neg = [s for s, lab in zip(scores, labels, strict=True) if not lab]
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def brier(probabilities: Sequence[float], labels: Sequence[bool]) -> float | None:
    if not probabilities:
        return None
    return sum((p - float(lab)) ** 2 for p, lab in zip(probabilities, labels, strict=True)) / len(probabilities)


def bucket_rates(scores: Sequence[float], labels: Sequence[bool], buckets: int = 5) -> list[dict]:
    """Taux de conversion par quantile de score (contrôle de monotonicité)."""
    pairs = sorted(zip(scores, labels, strict=True), key=lambda p: p[0])
    n = len(pairs)
    out = []
    for b in range(buckets):
        chunk = pairs[b * n // buckets : (b + 1) * n // buckets]
        if not chunk:
            continue
        out.append({
            "bucket": b + 1,
            "score_min": round(chunk[0][0], 3),
            "score_max": round(chunk[-1][0], 3),
            "n": len(chunk),
            "rate": sum(lab for _, lab in chunk) / len(chunk),
        })
    return out


def percentile(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)
