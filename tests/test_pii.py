from canon_appels.pii import mask_pii, pseudonymize


def test_phone_email_and_names_are_masked():
    res = mask_pii("Oui, je m'appelle Claire Fontaine, mon numéro c'est le 06 39 98 12 34, "
                   "et mon mail c'est claire.fontaine@example.com.")
    assert "Claire" not in res.text and "Fontaine" not in res.text
    assert "06 39" not in res.text and "@" not in res.text
    assert res.counts["name"] >= 1 and res.counts["phone"] == 1 and res.counts["email"] == 1


def test_agent_name_and_bank_details_are_masked():
    res = mask_pii("Exemple Location bonjour, Karim à l'appareil. Mon IBAN est FR76 3000 6000 0112 3456 7890 189.")
    assert "Karim" not in res.text and "FR76" not in res.text
    assert res.counts["iban"] == 1


def test_business_values_are_kept():
    text = "Je la récupère à l'aéroport le 12 juillet, dossier EX-48213, pour 320 euros."
    assert mask_pii(text).text == text


def test_pseudonyms_are_stable_and_keyed():
    assert pseudonymize("lead", "x", b"k1") == pseudonymize("lead", "x", b"k1")
    assert pseudonymize("lead", "x", b"k1") != pseudonymize("lead", "x", b"k2")
