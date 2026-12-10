import copy

from canon_appels.contract import domain_errors, schema_errors, validation_errors
from tests.conftest import RESERVATION, make_call


def test_every_synthetic_call_yields_a_valid_contract(corpus, pipeline, domain):
    for gc in corpus:
        contract = pipeline.analyze(gc.call)
        assert validation_errors(contract, domain) == []
        assert contract["transcription"]["pii_masked"] is True
        assert 2 <= len(contract["scoring"]["factors"]) <= 5


def test_schema_rejects_unmasked_or_unknown_fields(pipeline):
    contract = pipeline.analyze(make_call(RESERVATION))
    unmasked = copy.deepcopy(contract)
    unmasked["transcription"]["pii_masked"] = False
    assert schema_errors(unmasked)
    extra = copy.deepcopy(contract)
    extra["free_text"] = "non prévu"
    assert schema_errors(extra)


def test_domain_vocabulary_is_checked(pipeline, domain):
    contract = pipeline.analyze(make_call(RESERVATION))
    contract["nlu"]["primary_intent"] = "achat_immobilier"
    contract["nlu"]["entities"][0]["role"] = "inconnu"
    errors = domain_errors(contract, domain)
    assert any("achat_immobilier" in e for e in errors)
    assert any("inconnu" in e for e in errors)


def test_contract_carries_versions_and_latencies(pipeline, domain):
    contract = pipeline.analyze(make_call(RESERVATION))
    versioning = contract["versioning"]
    assert versioning["components"]["domain"] == domain.version
    assert set(versioning["latency_ms"]) == {"asr", "diarization", "nlu", "summary", "scoring", "total"}
    assert contract["crm_write_back"]["status"] == "pending"
