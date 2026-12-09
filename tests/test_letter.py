"""La lettre reprend la decision et n'accuse jamais le client."""

import pytest

from vericlaim.letter import draft_letter


@pytest.mark.parametrize("claim_id, must_contain", [
    ("CLM-SYN-001", "1550 EUR"),
    ("CLM-SYN-002", "devis de reparation"),
    ("CLM-SYN-003", "verification complementaire"),
    ("CLM-SYN-004", "C-02"),
])
def test_letter_matches_decision(claim_id, must_contain, run, official_claims):
    _, d = run(official_claims[claim_id])
    letter = draft_letter(d)
    assert must_contain in letter
    assert "fraud" not in letter.lower()  # jamais d'accusation dans le courrier client
