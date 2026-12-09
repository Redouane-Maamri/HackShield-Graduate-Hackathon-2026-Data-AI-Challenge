"""Les 4 cas imposes par RESULTS_EXPECTATIONS.md / EVALUATOR_GUIDE.md."""

import pytest

CASES = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]


@pytest.mark.parametrize("claim_id", CASES)
def test_decision_route_and_risk(claim_id, run, official_claims, expected):
    _, d = run(official_claims[claim_id])
    exp = expected[claim_id]
    assert d.decision == exp["coverage_decision"]
    assert d.route == exp["route"]
    assert d.fraud_risk == exp["fraud_risk"]


@pytest.mark.parametrize("claim_id", CASES)
def test_required_clauses_are_cited(claim_id, run, official_claims, expected):
    _, d = run(official_claims[claim_id])
    assert set(expected[claim_id]["required_citations"]) <= set(d.citations)


def test_001_applies_deductible(run, official_claims):
    _, d = run(official_claims["CLM-SYN-001"])
    assert d.eligible_amount_eur == 1850 - 300
    assert "ev-pdf-repair-estimate-amount" in d.citations


def test_003_flags_contradictions_without_accusing(run, official_claims):
    store, d = run(official_claims["CLM-SYN-003"])
    codes = {s.code for s in store.fraud.details}
    assert {"estimate_before_incident", "amount_mismatch_x2"} <= codes
    assert d.needs_human_review and d.decision == "undetermined"
    assert "pas une preuve de fraude" in d.explanation


def test_002_does_not_invent_a_conclusion(run, official_claims):
    _, d = run(official_claims["CLM-SYN-002"])
    assert d.eligible_amount_eur is None
    assert "devis de reparation manquant" in d.explanation
