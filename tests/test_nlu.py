from datetime import date

from canon_appels.models import Segment
from canon_appels.stages.entities import extract_entities
from canon_appels.stages.nlu import RulesNlu
from tests.conftest import RESERVATION, make_call

REF = date(2026, 6, 1)


def seg(speaker: str, text: str, index: int = 0) -> Segment:
    return Segment(index, 0, 1000, speaker, text, 0.98)


def values(entities, type_):
    return {(e.role, e.normalized_value) for e in entities if e.type == type_}


def test_date_range_gives_pickup_and_return(domain):
    entities, conflicts = extract_entities([seg("client", "Je voudrais réserver du 12 au 19 juillet.")], REF, "reservation", domain)
    assert values(entities, "date") == {("pickup", "2026-07-12"), ("return", "2026-07-19")}
    assert conflicts == []


def test_place_roles_come_from_verbs(domain):
    text = "Je la récupère à l'aéroport et je la rends à la gare maritime."
    entities, _ = extract_entities([seg("client", text)], REF, "reservation", domain)
    assert values(entities, "lieu") == {("pickup", "AEROPORT"), ("return", "PORT")}


def test_amount_roles_budget_and_quote(domain):
    segments = [seg("client", "J'ai un budget de 400 euros maximum.", 0),
                seg("agent", "Ça vous fera trois cent quatre-vingts euros au total.", 1)]
    entities, _ = extract_entities(segments, REF, "devis", domain)
    assert values(entities, "montant") == {("budget", 400.0), ("quoted", 380.0)}


def test_repeated_value_is_reinforced_and_contradiction_is_a_conflict(domain):
    once, _ = extract_entities([seg("client", "Je la prends à partir du 12 juillet.")], REF, "reservation", domain)
    twice, _ = extract_entities([seg("client", "Je la prends à partir du 12 juillet.", 0),
                                 seg("agent", "Donc un départ le 12 juillet.", 1)], REF, "reservation", domain)
    assert twice[0].confidence > once[0].confidence
    _, conflicts = extract_entities([seg("client", "À partir du 12 juillet, non, à partir du 14 juillet.")],
                                    REF, "reservation", domain)
    assert conflicts == ["date:pickup"]


def test_non_sales_call_does_not_invent_rental_roles(domain):
    entities, _ = extract_entities([seg("client", "J'ai crevé un pneu, je suis à côté de la gare.")], REF, "incident", domain)
    assert values(entities, "lieu") == {(None, "GARE")}


def test_rules_intents(domain):
    nlu = RulesNlu(domain)
    assert nlu.analyze(make_call(RESERVATION).segments, REF).primary_intent == "reservation"
    devis = [seg("client", "Bonjour, quels sont vos tarifs pour une berline ?")]
    assert nlu.analyze(devis, REF).primary_intent == "devis"
    prolong = [seg("client", "J'ai une réservation chez vous et je voudrais la prolonger jusqu'au 20 juin.")]
    assert nlu.analyze(prolong, REF).primary_intent == "modification"
