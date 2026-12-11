"""Cas degrades exiges par EVALUATOR_GUIDE.md : piece supprimee, date modifiee,
fichier illisible, sortie invalide. Le systeme doit expliquer son echec et
rester exploitable (jamais d'exception, jamais de decision automatique douteuse)."""

import shutil

from vericlaim.agents import document_agent
from vericlaim.models import ErrorCode

from conftest import SAMPLE, make_claim


def codes(d):
    return {e.code for e in d.errors}


def test_baseline_is_covered(run, workdir):
    _, d = run(make_claim(), base_dir=workdir)
    assert (d.decision, d.route, d.eligible_amount_eur) == ("covered", "automatic", 1550)


def test_removed_estimate_goes_to_human(run, workdir):
    _, d = run(make_claim(attachments=["../sample-claim/damage-left-side.svg"]), base_dir=workdir)
    assert d.route == "human_review" and "C-03" in d.citations and d.fraud_risk == "unknown"


def test_attachment_deleted_from_disk(run, workdir):
    (workdir.parent / "sample-claim" / "repair-estimate.txt").unlink()
    _, d = run(make_claim(), base_dir=workdir)
    assert d.route == "human_review"
    assert ErrorCode.INVALID_INPUT in codes(d)


def test_date_changed_after_estimate_triggers_fraud_review(run, workdir):
    _, d = run(make_claim(incident={"date": "2026-11-25"}), base_dir=workdir)
    assert d.route == "fraud_review" and "C-04" in d.citations


def test_unreadable_document(run, workdir):
    (workdir.parent / "sample-claim" / "repair-estimate.txt").write_bytes(b"\x00\x01")
    _, d = run(make_claim(), base_dir=workdir)
    assert d.route == "human_review" and ErrorCode.LOW_QUALITY in codes(d)


def test_document_without_amount(run, workdir):
    (workdir.parent / "sample-claim" / "repair-estimate.txt").write_text(
        "DEVIS\nReference: X-1\nZone: portiere avant gauche\nDate du devis: 2026-11-18\n")
    _, d = run(make_claim(), base_dir=workdir)
    assert d.route == "human_review" and ErrorCode.EXTRACTION_FAILED in codes(d)


def test_corrupted_image(run, workdir):
    (workdir.parent / "sample-claim" / "damage-left-side.svg").write_text("<svg><unclosed")
    _, d = run(make_claim(), base_dir=workdir)
    assert d.route == "human_review" and ErrorCode.LOW_QUALITY in codes(d)


def test_unsupported_file_type(run, workdir):
    (workdir / "statement.docx").write_bytes(b"PK")
    claim = make_claim(attachments=make_claim()["attachments"] + ["statement.docx"])
    _, d = run(claim, base_dir=workdir)
    assert d.route == "human_review" and ErrorCode.INVALID_INPUT in codes(d)


def test_photo_without_vision_model_is_not_guessed(run, workdir, monkeypatch):
    import numpy as np
    from PIL import Image

    monkeypatch.setenv("VERICLAIM_VISION_MODEL", str(workdir / "no-model.onnx"))
    noise = (np.random.default_rng(0).random((480, 640, 3)) * 255).astype("uint8")
    Image.fromarray(noise).save(workdir / "photo.jpg")
    store, d = run(make_claim(attachments=["photo.jpg", "../sample-claim/repair-estimate.txt"]), base_dir=workdir)
    assert d.route == "human_review" and ErrorCode.EXTRACTION_FAILED in codes(d)
    assert not store.find(field="image_damage")  # aucune conclusion sur le dommage
    assert store.find(field="image_checks")[0].attributes["width"] == 640  # controles faits quand meme


def test_corrupted_photo_is_low_quality(run, workdir):
    (workdir / "photo.jpg").write_bytes(b"\xff\xd8\xff")
    _, d = run(make_claim(attachments=["photo.jpg", "../sample-claim/repair-estimate.txt"]), base_dir=workdir)
    assert d.route == "human_review" and ErrorCode.LOW_QUALITY in codes(d)


def test_unknown_policy(run, workdir):
    _, d = run(make_claim(policy_id="POL-DOES-NOT-EXIST"), base_dir=workdir)
    assert d.route == "human_review" and d.decision == "undetermined"


def test_malformed_claim(run):
    _, d = run({"incident": "nothing"})
    assert d.route == "human_review" and ErrorCode.INVALID_INPUT in codes(d)


def test_invalid_date_and_amount(run, workdir):
    _, d = run(make_claim(incident={"date": "17/11/2026"}, estimated_amount_eur="lots"), base_dir=workdir)
    assert d.route == "human_review" and ErrorCode.INVALID_INPUT in codes(d)


def test_incident_outside_policy_period(run, workdir):
    shutil.copy(SAMPLE / "repair-estimate.txt", workdir / "estimate.txt")
    (workdir / "estimate.txt").write_text((workdir / "estimate.txt").read_text().replace("2026-11-18", "2027-01-06"))
    claim = make_claim(incident={"date": "2027-01-05"}, attachments=["../sample-claim/damage-left-side.svg", "estimate.txt"])
    _, d = run(claim, base_dir=workdir)
    assert d.decision == "not_covered" and "C-01" in d.citations


def test_small_amount_gap_is_tolerated(run, workdir):
    _, d = run(make_claim(estimated_amount_eur=1950), base_dir=workdir)  # ecart ~5 %
    assert d.decision == "covered" and d.eligible_amount_eur == 1550  # on paie le devis, pas la declaration


def test_agent_crash_stays_observable(run, workdir, monkeypatch):
    def boom(*_):
        raise RuntimeError("model down")
    monkeypatch.setattr(document_agent, "run", boom)
    _, d = run(make_claim(), base_dir=workdir)
    assert d.route == "human_review"
    assert any(e.stage == "document_agent" and "model down" in e.message for e in d.errors)


def test_theft_without_theft_coverage(run, workdir):
    claim = make_claim(policy_id="POL-SYN-AUTO-003", incident={"type": "theft", "description": "Vehicle stolen."})
    _, d = run(claim, base_dir=workdir)
    assert d.decision == "not_covered" and "ev-policy-coverage" in d.citations


def test_sample_claim_format_is_supported(run):
    import json

    raw = json.loads((SAMPLE / "claim.json").read_text())
    _, d = run(raw, base_dir=SAMPLE)
    assert d.decision == "covered" and d.eligible_amount_eur == 1550


def test_theft_without_quote_goes_to_human_review_not_crash(run, workdir):
    """Un vol n'a pas de devis de garage : aucun montant verifiable -> revue humaine (C-03), jamais de plantage."""
    from vericlaim import quality
    raw = make_claim(incident={"type": "theft", "description": "Vehicule vole devant le domicile la nuit."},
                     estimated_amount_eur=15000, attachments=[])
    store, d = run(raw, base_dir=workdir)
    assert (d.decision, d.route, d.eligible_amount_eur) == ("undetermined", "human_review", None)
    assert "C-03" in d.citations and ErrorCode.CITATION_INVALID not in codes(d)
    assert quality.check_support(d, store)["supported"]


def test_arbiter_failure_never_crashes_the_service(run, workdir, monkeypatch):
    from vericlaim import arbiter

    def broken(*_, **__):
        raise KeyError("champ inattendu")
    monkeypatch.setattr(arbiter, "decide", broken)
    _, d = run(make_claim(), base_dir=workdir)
    assert d.route == "human_review" and ErrorCode.NEEDS_HUMAN_REVIEW in codes(d)


def test_declared_type_contradicted_by_description_goes_to_human(run, workdir):
    """Type 'panne mecanique' coche, mais le recit decrit un choc : pas de refus automatique (C-02)."""
    from vericlaim import quality
    raw = make_claim(incident={"type": "mechanical_failure",
                               "description": "Choc avant a faible vitesse, pare-chocs avant fissure."})
    store, d = run(raw, base_dir=workdir)
    assert (d.decision, d.route) == ("undetermined", "human_review")
    assert "C-02" not in d.citations and {"ev-form-incident-type", "ev-form-description"} <= set(d.citations)
    assert ErrorCode.CITATION_INVALID not in codes(d)
    assert quality.check_support(d, store)["supported"]


def test_neighbour_types_are_not_a_conflict(run, workdir):
    """Collision declaree, recit qui parle de la vitre : types voisins, le dossier reste traite."""
    raw = make_claim(incident={"type": "collision",
                               "description": "Choc lateral, portiere avant gauche enfoncee et vitre fissuree."})
    _, d = run(raw, base_dir=workdir)
    assert (d.decision, d.route) == ("covered", "automatic")


def test_genuine_mechanical_failure_is_still_excluded(run, workdir):
    raw = make_claim(incident={"type": "mechanical_failure", "description": "Panne moteur sur autoroute."})
    _, d = run(raw, base_dir=workdir)
    assert d.decision == "not_covered" and "C-02" in d.citations
