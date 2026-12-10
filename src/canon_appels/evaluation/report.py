"""Rapport d'évaluation (Markdown + JSON) : critères d'acceptation, comparaison aux baselines,
entités, robustesse, scoring, performance. Le JSON est la source ; le Markdown en est la
lecture humaine, régénérée à chaque exécution."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from canon_appels.config import PIPELINE_VERSION
from canon_appels.domain import Domain
from canon_appels.evaluation.harness import SYSTEM_LABELS, SYSTEMS

DIFFICULTY_LABELS = {
    "standard": "Standard",
    "indirecte": "Formulation indirecte (sans les mots-clés des règles)",
    "ambigue": "Deux intentions dans la même demande",
    "correction": "Le client corrige une date",
    "duree": "Retour exprimé en durée (« pour une semaine »)",
    "date_relative": "Départ relatif (« samedi prochain »)",
    "autre_agence": "L'agent évoque une autre agence",
    "inexploitable": "Appel inexploitable",
}


def pct(value: float | None, digits: int = 1) -> str:
    return "—" if value is None else f"{value * 100:.{digits}f} %".replace(".", ",")


def num(value: float | None, digits: int = 2) -> str:
    return "—" if value is None else f"{value:.{digits}f}".replace(".", ",")


def corpus_fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def render(results: dict, bench: dict | None, domain: Domain, corpus_path: Path) -> str:
    s = results["systems"]
    m = s["modele"]
    lines = [
        "# Rapport d'évaluation — canon d'analyse d'appels",
        "",
        f"Généré le {datetime.now(UTC):%Y-%m-%d %H:%M} UTC · pipeline {PIPELINE_VERSION} · pack métier {domain.version} · "
        f"NLU appris `{results['models']['nlu']}`",
        "",
        f"Corpus : `{corpus_path.name}` (empreinte {corpus_fingerprint(corpus_path)}), {results['corpus']['calls']} appels "
        f"**synthétiques** ; apprentissage {results['corpus']['train']}, test {results['corpus']['test']}. Toutes les mesures "
        "ci-dessous portent sur la partie test.",
        "",
        "> Ces chiffres valident la chaîne et la méthode d'évaluation sur des données fictives. Ils ne disent rien de la "
        "performance sur de vrais appels : pour cela, remplacer le corpus par une vérité terrain labellisée (même format, "
        "voir docs/evaluation.md) et relancer `canon-appels eval`.",
        "",
        "## Critères d'acceptation",
        "",
        "| Critère | Cible | Mesure | Atteint |",
        "|---|---|---|---|",
    ]
    for row in results["acceptance"]:
        met = "—" if row["met"] is None else ("oui" if row["met"] else "**non**")
        lines.append(f"| {row['label']} | {row['target']} | {pct(row['value'])} | {met} |")
    if bench:
        lat = bench["latency_ms"]["total"]["p95"]
        lines.append(f"| Latence de traitement p95 (hors moteur ASR) | ≤ {bench['targets']['latency_p95_ms']['target'] // 1000} s | "
                     f"{num(lat, 1)} ms | {'oui' if bench['targets']['latency_p95_ms']['met'] else '**non**'} |")
        lines.append(f"| Coût par minute d'audio | ≤ {num(bench['targets']['eur_per_audio_minute']['target'])} € | "
                     f"{num(bench['eur_per_audio_minute'])} € | {'oui' if bench['targets']['eur_per_audio_minute']['met'] else '**non**'} |")

    lines += [
        "",
        "## Comparaison aux baselines",
        "",
        "| Indicateur | " + " | ".join(SYSTEM_LABELS[k] for k in SYSTEMS) + " |",
        "|---|" + "---|" * len(SYSTEMS),
        "| Intention principale juste | " + " | ".join(pct(s[k]["nlu"]["intent"]["accuracy"]) for k in SYSTEMS) + " |",
        "| F1 macro des intentions | " + " | ".join(num(s[k]["nlu"]["intent"]["macro_f1"]) for k in SYSTEMS) + " |",
        "| F1 des entités (type, rôle, valeur) | " + " | ".join(num(s[k]["nlu"]["entities"]["micro"]["f1"]) for k in SYSTEMS) + " |",
        "| Champs CRM correctement renseignés | " + " | ".join(pct(s[k]["nlu"]["crm_field_recall"]) for k in SYSTEMS) + " |",
        "| Erreurs critiques (valeurs fausses / extraites) | " + " | ".join(pct(s[k]["nlu"]["critical"]["error_rate"]) for k in SYSTEMS) + " |",
        "| Omissions critiques | " + " | ".join(pct(s[k]["nlu"]["critical"]["miss_rate"]) for k in SYSTEMS) + " |",
        "",
        "Intention juste par type d'appel :",
        "",
        "| Type d'appel | Appels | " + " | ".join(SYSTEM_LABELS[k] for k in SYSTEMS) + " |",
        "|---|---|" + "---|" * len(SYSTEMS),
    ]
    for difficulty, row in results["by_difficulty"].items():
        label = DIFFICULTY_LABELS.get(difficulty, difficulty)
        lines.append(f"| {label} | {row['n']} | " + " | ".join(pct(row[k]) for k in SYSTEMS) + " |")

    ct = m["contract"]
    lines += [
        "",
        "## Contrat, garde-fous et write-back (modèle appris)",
        "",
        "| Indicateur | Valeur |",
        "|---|---|",
        f"| Contrats valides (schéma + pack métier) | {pct(ct['valid'])} |",
        f"| Complétude des champs obligatoires | {pct(ct['completeness'])} |",
        f"| Appels en faible confiance | {pct(ct['low_confidence_rate'])} |",
        f"| Faibles confiances signalées avec raison et action | {pct(ct['low_confidence_flagged'])} |",
        f"| Appels avec erreur critique repérés par les garde-fous | {pct(ct['errors_caught'])} ({ct['calls_with_critical_error']} appels concernés) |",
        f"| Appels inexploitables détectés comme tels | {pct(ct['unanalyzable_detected'])} |",
        f"| Écriture automatique (décision write) | {pct(ct['written']['auto_write_rate'])} |",
        f"| Valeurs critiques écrites dans le CRM | {ct['written']['written']} |",
        f"| … dont fausses | {pct(ct['written']['error_rate'])} |",
        f"| Issue de l'appel juste | {pct(ct['outcome_accuracy'])} |",
        f"| Sentiment juste | {pct(ct['sentiment_accuracy'])} |",
        "",
        "## Entités par type (modèle appris)",
        "",
        "| Type | Précision | Rappel | F1 | Effectif |",
        "|---|---|---|---|---|",
    ]
    for type_, v in m["nlu"]["entities"]["per_type"].items():
        lines.append(f"| {type_} | {num(v['precision'])} | {num(v['recall'])} | {num(v['f1'])} | {v['support']} |")

    lines += [
        "",
        "## Robustesse au bruit de transcription (modèle appris)",
        "",
        "Bruit ASR simulé (substitutions, dont chiffres et mots de nombres, suppressions, hésitations), confiance des segments "
        "dégradée en conséquence. « Écrites » : valeurs critiques qui passeraient les garde-fous et le write-back.",
        "",
        "| WER cible | WER mesuré | Intention juste | Erreurs critiques (brutes) | Faible confiance | Écriture auto | Erreurs critiques écrites |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results["robustness"]:
        lines.append(f"| {pct(r['noise_wer'], 0)} | {pct(r['measured_wer'])} | {pct(r['intent_accuracy'])} | "
                     f"{pct(r['critical_error_rate'])} | {pct(r['low_confidence_rate'])} | {pct(r['auto_write_rate'])} | "
                     f"{pct(r['written_critical_error_rate'])} ({r['written_values']} valeurs) |")

    sc = m["scoring"]
    conv = sc["conversion"]
    lines += [
        "",
        "## Scoring (modèle appris)",
        "",
        f"- Accord avec la moyenne de deux experts (kappa pondéré quadratique, 5 classes) : {num(sc['kappa_model_vs_experts'])} "
        f"(accord entre experts : {num(sc['kappa_inter_experts'])}) ; Spearman : {num(sc['spearman_model_vs_experts'])}.",
        f"- Probabilité de conversion estimée vs conversion observée ({conv['n']} appels commerciaux) : AUC {num(conv['auc'])}, "
        f"Brier {num(conv['brier'], 3)}, Spearman sur les quintiles {num(conv['spearman_buckets'])}.",
        "",
        "| Quintile | Probabilité estimée | Appels | Conversion observée |",
        "|---|---|---|---|",
    ]
    for b in conv["buckets"]:
        lines.append(f"| {b['bucket']} | {num(b['score_min'])} – {num(b['score_max'])} | {b['n']} | {pct(b['rate'])} |")

    if bench:
        lat = bench["latency_ms"]
        lines += [
            "",
            "## Performance",
            "",
            f"{bench['calls']} appels × {bench['repeats']} passages, Python {bench['environment']['python']}, "
            f"{bench['environment']['platform']}.",
            "",
            "| Étape | p50 (ms) | p95 (ms) |",
            "|---|---|---|",
        ]
        for stage in ("asr", "diarization", "nlu", "summary", "scoring", "total"):
            lines.append(f"| {stage} | {num(lat[stage]['p50'], 1)} | {num(lat[stage]['p95'], 1)} |")
        lines += [
            "",
            f"Débit : {num(bench['throughput_calls_per_second'], 0)} appels par seconde sur un cœur. Coût : "
            f"{num(bench['eur_per_audio_minute'])} € par minute d'audio (profil local, sans moteur ASR ni LLM payant).",
        ]
    lines += [
        "",
        "## Limites",
        "",
        "- Corpus synthétique : formulations générées à partir de gabarits, sans bruit réel, accents, chevauchements ni "
        "hors-sujet. Les scores sont donc optimistes ; seule une vérité terrain labellisée les rend probants.",
        "- Pas de moteur de reconnaissance vocale dans le canon : la robustesse est mesurée sur un bruit simulé.",
        "- Les scores « experts » et la conversion sont simulés à partir du scénario de chaque appel.",
        "",
    ]
    return "\n".join(lines)


def write_report(results: dict, bench: dict | None, domain: Domain, corpus_path: Path, md_path: Path) -> None:
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render(results, bench, domain, corpus_path), encoding="utf-8")
    payload = {"pipeline_version": PIPELINE_VERSION, "domain_version": domain.version,
               "corpus_fingerprint": corpus_fingerprint(corpus_path), "evaluation": results, "benchmark": bench}
    md_path.with_suffix(".json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
