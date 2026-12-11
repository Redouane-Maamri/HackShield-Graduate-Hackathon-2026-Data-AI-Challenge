"""Tests unitaires des briques : extraction, analyse d'image, formule de fraude, recherche de clauses."""

from vericlaim.agents import document_agent, image_agent
from vericlaim.contract import ClauseRetriever, load_clauses
from vericlaim.fraud import WEIGHTS, risk_level

from conftest import SAMPLE, SYN


def test_amount_formats():
    assert document_agent._to_number("1 850,00 ") == 1850.0
    assert document_agent._to_number("1850") == 1850.0
    assert document_agent._to_number("2,450.50") == 2450.5
    # bug trouve pendant la validation : "1.850,00" etait lu 1.85
    assert document_agent._to_number("1.850,00") == 1850.0
    assert document_agent._to_number("1.850") == 1850.0
    assert document_agent._to_number("1850,5") == 1850.5


def test_ttc_is_preferred_over_ht():
    text = "Total HT: 1500 EUR\nTVA: 300 EUR\nTotal TTC: 1800 EUR\n"
    assert document_agent.extract_amount(text) == (1800.0, "ttc")
    assert document_agent.extract_amount("Total HT : 1 500,00 EUR") == (1500.0, "ht")
    assert document_agent.extract_amount("Montant total TTC: 1850 EUR") == (1850.0, "ttc")


def test_estimate_extraction():
    evs, errs = document_agent.run(SAMPLE / "repair-estimate.txt", "repair-estimate.txt")
    fields = {e.attributes["field"]: e for e in evs}
    assert not errs
    assert fields["estimate_amount"].attributes["amount_eur"] == 1850
    assert fields["estimate_date"].attributes["estimate_date"] == "2026-11-18"
    assert {"front", "left", "side"} <= set(fields["estimate_zone"].attributes["zones"])


def test_svg_damage_detection():
    assert image_agent.analyse_svg(SAMPLE / "damage-left-side.svg")["damage_visible"] is True
    assert image_agent.analyse_svg(SAMPLE / "damage-front-bumper.svg")["damage_visible"] is False
    assert image_agent.analyse_svg(SAMPLE / "damage-rear-view.svg")["damage_visible"] is False


def test_svg_caption_and_shapes_disagree_lowers_confidence(tmp_path):
    svg = tmp_path / "x.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><title>Vue sans dommage notable</title>'
                   '<rect fill="#dd2222"/></svg>')
    assert image_agent.analyse_svg(svg)["confidence"] == 0.5


def test_noisy_or_formula():
    # deux signaux 0.45 -> 1 - 0.55^2 = 0.6975 ; le score ne depasse jamais 1
    combined = 1 - (1 - WEIGHTS["estimate_before_incident"]) * (1 - WEIGHTS["amount_mismatch_x2"])
    assert round(combined, 4) == 0.6975
    assert risk_level(0.7) == "high" and risk_level(0.4) == "medium" and risk_level(0.1) == "low"


def test_clause_retrieval_finds_the_right_clause():
    r = ClauseRetriever(load_clauses(SYN / "contracts" / "auto-policy-synthetic.md"))
    assert r.search("mechanical failure engine excluded")[0][0].clause_id == "C-02"
    assert r.search("deductible subtracted from repair amount")[0][0].clause_id == "C-05"
    assert r.search("missing evidence of the damage")[0][0].clause_id == "C-03"
    assert r.search("contradictions fraud review")[0][0].clause_id == "C-04"


def test_download_model_writes_both_files(tmp_path):
    """La commande `download-model` (Release GitHub) fonctionne aussi avec une URL locale."""
    from vericlaim.__main__ import MODEL_FILES, download_model

    src = tmp_path / "release"
    src.mkdir()
    for name in MODEL_FILES:
        (src / name).write_bytes(b"x" * 10)
    download_model(src.as_uri(), tmp_path / "models")
    assert all((tmp_path / "models" / n).read_bytes() == b"x" * 10 for n in MODEL_FILES)
