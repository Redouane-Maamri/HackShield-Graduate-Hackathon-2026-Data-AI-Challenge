"""Les nouvelles mesures doivent DETECTER les problemes, pas seulement dire oui.

Chaque test casse volontairement quelque chose (montant accorde, clause, preuve citee,
etiquette d'extraction, agent) et verifie que la mesure le signale.
"""

from vericlaim import quality
from vericlaim.agents import document_agent

from conftest import SYN, make_claim


def rule(d):
    return [s.rule for s in d.rule_path if s.triggered][-1]


# ------------------------------------------------------------------ soutien des citations

def test_correct_covered_decision_is_supported(run, workdir):
    store, d = run(make_claim(), base_dir=workdir)
    check = quality.check_support(d, store)
    assert check["supported"] and all(check["citations"].values())


def test_wrong_amount_is_not_supported(run, workdir):
    store, d = run(make_claim(), base_dir=workdir)
    tampered = d.model_copy(update={"eligible_amount_eur": 1850.0})  # franchise oubliee
    check = quality.check_support(tampered, store)
    assert not check["supported"] and any("franchise" in p for p in check["problems"])


def test_missing_clause_is_not_supported(run, workdir):
    store, d = run(make_claim(), base_dir=workdir)
    tampered = d.model_copy(update={"citations": [c for c in d.citations if c != "C-05"]})
    assert any("C-05" in p for p in quality.check_support(tampered, store)["problems"])


def test_irrelevant_evidence_is_flagged(run, workdir):
    store, d = run(make_claim(), base_dir=workdir)
    tampered = d.model_copy(update={"citations": d.citations + ["ev-form-description"]})
    check = quality.check_support(tampered, store)
    assert check["citations"]["ev-form-description"] is False and not check["supported"]


def test_out_of_period_refusal_is_checked_against_cited_dates(run, workdir):
    store, d = run(make_claim(incident={"date": "2020-01-15"}), base_dir=workdir)
    assert (d.decision, rule(d)) == ("not_covered", 2)
    assert quality.check_support(d, store)["supported"]
    period = store.get("ev-policy-period")
    period.attributes["effective_from"] = "2019-01-01"  # la date citee devient valide
    assert any("dans la periode" in p for p in quality.check_support(d, store)["problems"])


def test_mechanical_failure_must_cite_c02(run, official_claims):
    store, d = run(official_claims["CLM-SYN-004"])
    assert quality.check_support(d, store)["supported"]
    tampered = d.model_copy(update={"citations": [c for c in d.citations if c != "C-02"]})
    assert any("C-02" in p for p in quality.check_support(tampered, store)["problems"])


# ------------------------------------------------------------------ extraction

def test_extraction_matches_hand_labels(run, workdir):
    store, _ = run(make_claim(), base_dir=workdir)
    labels = quality.load_labels(SYN)
    ex = quality.extraction_accuracy({"CLM-TEST-001": store}, labels)
    assert ex["overall_accuracy"] == 1.0 and ex["fields_checked"] >= 5


def test_extraction_reports_a_wrong_value(run, workdir):
    store, _ = run(make_claim(), base_dir=workdir)
    labels = {"documents": {"../sample-claim/repair-estimate.txt": {"amount_eur": 1900}}, "images": {}}
    ex = quality.extraction_accuracy({"CLM-TEST-001": store}, labels)
    assert ex["overall_accuracy"] == 0.0
    assert ex["mismatches"][0]["expected"] == 1900 and ex["mismatches"][0]["extracted"] == 1850


def test_unreadable_piece_must_be_refused(run, workdir):
    (workdir.parent / "sample-claim" / "repair-estimate.txt").write_bytes(b"\x00\x01\xff\xfe corrompu")
    store, _ = run(make_claim(), base_dir=workdir)
    labels = {"documents": {"../sample-claim/repair-estimate.txt": {"readable": False}}, "images": {}}
    ur = quality.extraction_accuracy({"CLM-TEST-001": store}, labels)["unreadable_refused"]
    assert ur == {**ur, "expected": 1, "correct": 1, "rate": 1.0}


# ------------------------------------------------------------------ execution des agents

def test_agent_crash_is_counted(run, workdir, monkeypatch):
    def boom(*_):
        raise RuntimeError("panne simulee")
    monkeypatch.setattr(document_agent, "run", boom)
    _, d = run(make_claim(), base_dir=workdir)
    health = quality.agent_health([d])
    assert health["per_agent"]["document_agent"]["crash"] == 1
    assert health["per_agent"]["form_agent"]["crash"] == 0
    assert d.route == "human_review"
