import json

from canon_appels.audit import AuditLog, audit_errors
from canon_appels.cli import main
from canon_appels.evaluation import metrics as M
from canon_appels.evaluation.harness import evaluate
from tests.conftest import RESERVATION, make_call


def test_metrics_known_values():
    assert M.cohen_kappa([0, 1, 2, 3], [0, 1, 2, 3], "quadratic", [0, 1, 2, 3]) == 1.0
    assert M.wer("je la prends le douze", "je la prend le douze") == 0.2
    gold = [[{"type": "date", "role": "pickup", "normalized": "2026-07-12"}]]
    pred = [[{"type": "date", "role": "pickup", "normalized": "2026-07-11"},
             {"type": "date", "role": "pickup", "normalized": "2026-07-12"}]]
    crit = M.critical_errors(gold, pred, ("date",))
    assert crit["predicted"] == 2 and crit["wrong"] == 1 and crit["missed"] == 0


def test_evaluation_compares_three_systems(corpus, domain):
    results = evaluate(corpus, domain)
    assert set(results["systems"]) == {"sans_ia", "regles", "modele"}
    assert {r["key"] for r in results["acceptance"]} >= {"completeness", "critical_error_rate", "valid"}
    assert [r["noise_wer"] for r in results["robustness"]] == [0.0, 0.1, 0.2, 0.3]
    modele = results["systems"]["modele"]
    assert modele["contract"]["valid"] == 1.0
    assert modele["contract"]["low_confidence_flagged"] == 1.0
    # Les notes manuelles renseignent bien moins de champs que l'analyse de l'appel.
    assert results["systems"]["sans_ia"]["nlu"]["crm_field_recall"] < modele["nlu"]["crm_field_recall"]


def test_audit_log_never_contains_transcript_text(tmp_path, pipeline):
    audit = AuditLog(tmp_path)
    pipeline.audit = audit
    contract = pipeline.analyze(make_call(RESERVATION))
    audit.human_review(contract["metadata"]["call_id"], "agent_test01", "corrected", ["pickup_date"])
    lines = [json.loads(line) for line in audit.path().read_text(encoding="utf-8").splitlines()]
    assert [r["event"] for r in lines] == ["analysis", "human_review"]
    for record in lines:
        assert audit_errors(record) == []
    raw = audit.path().read_text(encoding="utf-8")
    assert "citadine" not in raw and "aéroport" not in raw


def test_cli_analyze_then_validate(tmp_path, corpus):
    corpus_path = tmp_path / "calls.jsonl"
    from canon_appels.synth import generate, write_corpus

    write_corpus(generate(n=15, seed=3), corpus_path)
    out = tmp_path / "out"
    assert main(["analyze", "--corpus", str(corpus_path), "--out", str(out)]) == 0
    assert main(["validate", str(out / "contracts.jsonl")]) == 0
    audit_file = next((out / "audit").glob("*.jsonl"))
    assert main(["audit-check", str(audit_file)]) == 0
