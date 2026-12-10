"""Ligne de commande : canon-appels <commande>.

    synth        génère le corpus synthétique annoté
    analyze      analyse un corpus, simule le write-back CRM, écrit contrats et journal d'audit
    eval         évalue (sans IA / règles / modèle), mesure la performance, écrit le rapport
    bench        mesure seulement la performance
    validate     valide des contrats (JSON ou JSONL) : schéma + pack métier
    audit-check  valide un journal d'audit JSONL
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from canon_appels.config import OUTPUT_DIR, REPORTS_DIR, SYNTHETIC_CORPUS
from canon_appels.domain import load_domain


def _records(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    data = json.loads(text)
    return data if isinstance(data, list) else [data]


def cmd_synth(args) -> int:
    from canon_appels.synth import generate, write_corpus

    records = generate(n=args.n, seed=args.seed)
    write_corpus(records, args.out)
    print(f"{len(records)} appels synthétiques écrits dans {args.out}")
    return 0


def cmd_analyze(args) -> int:
    from canon_appels.audit import AuditLog
    from canon_appels.corpus import load_corpus
    from canon_appels.pipeline import Pipeline
    from canon_appels.writeback import CrmRecord, plan_write_back

    domain = load_domain()
    audit = AuditLog(args.out / "audit")
    pipeline = Pipeline(domain, audit=audit)
    calls = load_corpus(args.corpus)[: args.limit or None]
    args.out.mkdir(parents=True, exist_ok=True)
    decisions: dict[str, int] = {}
    with (args.out / "contracts.jsonl").open("w", encoding="utf-8") as fh:
        for gc in calls:
            contract = pipeline.analyze(gc.call)
            # Simulation du CRM : fiche vide, décision champ par champ, enregistrement dans le contrat.
            plan = plan_write_back(contract, CrmRecord(), domain, gc.call.thresholds)
            status = "skipped" if plan.decision == "none" else "success"
            contract["crm_write_back"] = plan.to_contract(status, gc.call.lead_id, datetime.now(UTC))
            audit.write_back(contract["metadata"]["call_id"], contract["crm_write_back"])
            decisions[plan.decision] = decisions.get(plan.decision, 0) + 1
            fh.write(json.dumps(contract, ensure_ascii=False) + "\n")
    print(f"{len(calls)} appels analysés → {args.out / 'contracts.jsonl'} ; décisions : {decisions}")
    print(f"journal d'audit → {audit.path()}")
    return 0


def cmd_eval(args) -> int:
    from canon_appels.corpus import load_corpus
    from canon_appels.evaluation.bench import benchmark
    from canon_appels.evaluation.harness import evaluate, split, train_model_nlu
    from canon_appels.evaluation.report import write_report
    from canon_appels.pipeline import Pipeline

    domain = load_domain()
    calls = load_corpus(args.corpus)
    results = evaluate(calls, domain)
    train, test = split(calls)
    bench = benchmark(Pipeline(domain, nlu=train_model_nlu(train, domain)), test, repeats=args.repeats)
    write_report(results, bench, domain, args.corpus, args.report)
    print(f"rapport → {args.report} (+ {args.report.with_suffix('.json').name})")
    failed = [r for r in results["acceptance"] if r["met"] is False]
    for r in results["acceptance"]:
        flag = "—" if r["met"] is None else ("ok " if r["met"] else "NON")
        value = "—" if r["value"] is None else f"{r['value'] * 100:.1f} %"
        print(f"  [{flag}] {r['label']} : {value} (cible {r['target']})")
    return 1 if failed and args.strict else 0


def cmd_bench(args) -> int:
    from canon_appels.corpus import load_corpus
    from canon_appels.evaluation.bench import benchmark
    from canon_appels.pipeline import Pipeline

    result = benchmark(Pipeline(load_domain()), load_corpus(args.corpus), repeats=args.repeats)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_validate(args) -> int:
    from canon_appels.contract import validation_errors

    domain = load_domain()
    bad = 0
    for path in args.files:
        for i, contract in enumerate(_records(path)):
            errors = validation_errors(contract, domain)
            if errors:
                bad += 1
                print(f"{path}#{i + 1} : " + " ; ".join(errors[:3]))
    print("tous les contrats sont valides" if not bad else f"{bad} contrat(s) invalide(s)")
    return 1 if bad else 0


def cmd_audit_check(args) -> int:
    from canon_appels.audit import audit_errors

    bad = 0
    for path in args.files:
        for i, record in enumerate(_records(path)):
            errors = audit_errors(record)
            if errors:
                bad += 1
                print(f"{path}#{i + 1} : " + " ; ".join(errors[:3]))
    print("journal conforme" if not bad else f"{bad} ligne(s) non conforme(s)")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="canon-appels", description="Canon de code : analyse d'appels commerciaux")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("synth", help="génère le corpus synthétique")
    p.add_argument("--n", type=int, default=240)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--out", type=Path, default=SYNTHETIC_CORPUS)
    p.set_defaults(func=cmd_synth)

    p = sub.add_parser("analyze", help="analyse un corpus et écrit contrats + journal d'audit")
    p.add_argument("--corpus", type=Path, default=SYNTHETIC_CORPUS)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--out", type=Path, default=OUTPUT_DIR)
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("eval", help="évalue et écrit le rapport")
    p.add_argument("--corpus", type=Path, default=SYNTHETIC_CORPUS)
    p.add_argument("--report", type=Path, default=REPORTS_DIR / "rapport-evaluation.md")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--strict", action="store_true", help="code retour 1 si un critère n'est pas atteint")
    p.set_defaults(func=cmd_eval)

    p = sub.add_parser("bench", help="mesure la performance")
    p.add_argument("--corpus", type=Path, default=SYNTHETIC_CORPUS)
    p.add_argument("--repeats", type=int, default=3)
    p.set_defaults(func=cmd_bench)

    p = sub.add_parser("validate", help="valide des contrats JSON / JSONL")
    p.add_argument("files", type=Path, nargs="+")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("audit-check", help="valide un journal d'audit JSONL")
    p.add_argument("files", type=Path, nargs="+")
    p.set_defaults(func=cmd_audit_check)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
