import copy

from canon_appels.config import DEFAULT_THRESHOLDS
from canon_appels.writeback import CrmRecord, plan_write_back
from tests.conftest import RESERVATION, make_call


def test_clean_call_is_written_field_by_field(pipeline, domain):
    contract = pipeline.analyze(make_call(RESERVATION))
    assert contract["guardrails"]["recommended_action"] == "auto_write"
    plan = plan_write_back(contract, CrmRecord(), domain, DEFAULT_THRESHOLDS)
    assert plan.decision == "write"
    assert plan.inject == {"pickup_date": "2026-07-12", "return_date": "2026-07-19", "pickup_location": "AEROPORT",
                           "return_location": "PORT", "quoted_amount_eur": 320.0, "vehicle_category": "citadine"}


def test_value_entered_by_a_user_is_never_overwritten(pipeline, domain):
    contract = pipeline.analyze(make_call(RESERVATION))
    record = CrmRecord(values={"pickup_location": "CENTRE"}, provenance={"pickup_location": "user"})
    plan = plan_write_back(contract, record, domain, DEFAULT_THRESHOLDS)
    assert "pickup_location" not in plan.inject
    assert {"field": "pickup_location", "reason": "conflit avec une valeur saisie par un utilisateur"} in plan.withheld


def test_low_confidence_only_attaches_the_analysis(pipeline, domain):
    contract = pipeline.analyze(make_call(RESERVATION))
    contract = copy.deepcopy(contract)
    contract["guardrails"]["low_confidence"] = True
    contract["guardrails"]["recommended_action"] = "human_review"
    plan = plan_write_back(contract, CrmRecord(), domain, DEFAULT_THRESHOLDS)
    assert plan.decision == "attach_only" and plan.inject == {} and plan.review_required
    assert {w["field"] for w in plan.withheld} >= {"pickup_date", "return_date"}


def test_conflicting_dates_block_automatic_writing(pipeline, domain):
    turns = RESERVATION[:1] + [("client", "Je voudrais réserver une citadine à partir du 12 juillet, non pardon, du 14 au 19 juillet.")]
    contract = pipeline.analyze(make_call(turns + RESERVATION[2:]))
    codes = {r["code"] for r in contract["guardrails"]["low_confidence_reasons"]}
    assert "critical_entity_conflict" in codes
    assert contract["guardrails"]["recommended_action"] == "human_review"
    assert plan_write_back(contract, CrmRecord(), domain, DEFAULT_THRESHOLDS).decision == "attach_only"


def test_unanalyzable_call_writes_nothing(pipeline, domain):
    contract = pipeline.analyze(make_call([("agent", "Exemple Location, bonjour ?"), ("client", "Allô... allô ?")]))
    g = contract["guardrails"]
    assert g["analyzable"] is False and g["recommended_action"] == "discard"
    assert contract["nlu"]["entities"] == []
    assert plan_write_back(contract, CrmRecord(), domain, DEFAULT_THRESHOLDS).decision == "none"
    assert plan_write_back(contract, None, domain, DEFAULT_THRESHOLDS).decision == "none"


def test_return_before_pickup_is_withheld(pipeline, domain):
    turns = [("client", "Je voudrais réserver une citadine, je la rends le 10 juillet."), ("agent", "C'est noté.")]
    contract = pipeline.analyze(make_call(RESERVATION[:1] + turns))
    record = CrmRecord(values={"pickup_date": "2026-07-12"}, provenance={"pickup_date": "user"})
    plan = plan_write_back(contract, record, domain, DEFAULT_THRESHOLDS)
    assert "return_date" not in plan.inject
    assert any(w["field"] == "return_date" for w in plan.withheld)
