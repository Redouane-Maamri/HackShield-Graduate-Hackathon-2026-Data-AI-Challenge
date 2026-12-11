"""Nouvelles modalites et signaux : PDF reel, photo reutilisee, EXIF, qualite photo,
zone de la photo, sortie du modele de vision, orchestration parallele, evaluation."""

import json
import shutil

import numpy as np
import pytest
from PIL import Image

from conftest import ROOT, make_claim
from vericlaim.agents import document_agent, image_agent, vision_model
from vericlaim.evaluate import evaluate_dir
from vericlaim.history import HistoryIndex, hamming
from vericlaim.models import ErrorCode

HOLDOUT = ROOT / "data" / "eval-holdout"
CONTRACT = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"


def codes(d):
    return {e.code for e in d.errors}


def photo(path, size=(800, 600), seed=0, exif_date=None, blur=False):
    """Image structuree (degrade + rectangles) avec du grain : nette, et stable au redimensionnement."""
    rng = np.random.default_rng(seed)
    h, w = size[1], size[0]
    arr = np.zeros((h, w, 3), dtype=np.float32)
    arr[..., 0] = np.linspace(0, 255, w)[None, :]
    arr[..., 1] = np.linspace(255, 0, h)[:, None]
    for _ in range(6):
        x, y = rng.integers(0, w - w // 4), rng.integers(0, h - h // 4)
        arr[y:y + h // 5, x:x + w // 5] = rng.integers(0, 255, 3)
    arr += rng.normal(0, 12, arr.shape)
    im = Image.fromarray(arr.clip(0, 255).astype("uint8"))
    if blur:
        im = Image.new("RGB", size, (128, 128, 128))
    exif = Image.Exif()
    if exif_date:
        exif[306] = exif_date  # DateTime
    im.save(path, exif=exif)
    return path


# ---------------------------------------------------------------- PDF


def test_real_pdf_estimate_is_parsed():
    evs, errs = document_agent.run(HOLDOUT / "docs" / "est-ho-021.pdf", "docs/est-ho-021.pdf")
    fields = {e.attributes["field"]: e for e in evs}
    assert not errs
    assert fields["estimate_amount"].attributes["amount_eur"] == 1960.0  # "1 960,00 EUR"
    assert fields["estimate_date"].attributes["estimate_date"] == "2026-10-14"
    assert "rear" in fields["estimate_zone"].attributes["zones"]


def test_broken_pdf_is_low_quality(tmp_path):
    (tmp_path / "devis.pdf").write_bytes(b"%PDF-1.4 truncated")
    _, errs = document_agent.run(tmp_path / "devis.pdf", "devis.pdf")
    assert errs and errs[0].code in {ErrorCode.LOW_QUALITY, ErrorCode.EXTRACTION_FAILED}


# ---------------------------------------------------------------- photo reutilisee


def test_reused_photo_goes_to_fraud_review(run):
    index = HistoryIndex.load(HOLDOUT / "history.json")
    claims = {c["claim_id"]: c for c in json.loads((HOLDOUT / "claims.json").read_text("utf-8"))}
    from vericlaim.pipeline import process_claim
    from vericlaim.intake import load_policies
    from vericlaim.contract import ClauseRetriever, load_clauses

    policies = load_policies(HOLDOUT / "policies.json")
    retriever = ClauseRetriever(load_clauses(CONTRACT))
    store, d = process_claim(claims["CLM-HO-012"], HOLDOUT, policies, retriever, index)
    reused = store.find(field="image_reused")
    assert reused and reused[0].attributes["previous_claim"] == "CLM-2025-118"
    assert d.route == "fraud_review" and d.decision == "undetermined"  # jamais un refus automatique
    assert reused[0].evidence_id in d.citations
    # Sans historique, le meme dossier est accepte : le signal vient bien de l'historique.
    _, d2 = process_claim(claims["CLM-HO-012"], HOLDOUT, policies, retriever)
    assert d2.route == "automatic"


def test_perceptual_hash_survives_resize(tmp_path):
    original = photo(tmp_path / "a.png", seed=3)
    with Image.open(original) as im:
        im.resize((400, 300)).save(tmp_path / "b.jpg", quality=70)
    a = image_agent.fingerprints(original)
    b = image_agent.fingerprints(tmp_path / "b.jpg")
    assert a["sha256"] != b["sha256"] and hamming(a["ahash"], b["ahash"]) <= 6


# ---------------------------------------------------------------- qualite photo / EXIF


def test_small_photo_is_low_quality(run, workdir):
    photo(workdir / "tiny.jpg", size=(160, 120))
    _, d = run(make_claim(attachments=["tiny.jpg", "../sample-claim/repair-estimate.txt"]), base_dir=workdir)
    assert d.route == "human_review" and ErrorCode.LOW_QUALITY in codes(d)


def test_blurry_photo_is_low_quality(run, workdir):
    photo(workdir / "flou.jpg", blur=True)
    _, d = run(make_claim(attachments=["flou.jpg", "../sample-claim/repair-estimate.txt"]), base_dir=workdir)
    assert any("floue" in e.message for e in d.errors)


def test_exif_date_before_incident_is_a_strong_signal(run, workdir, monkeypatch):
    photo(workdir / "old.jpg", exif_date="2026:10:01 09:12:00")
    monkeypatch.setattr(image_agent, "analyse_photo", lambda p: vision_model.interpret(
        np.array([0.9, 0.1, 0.1]), np.array([0.2, 0.7, 0.1]), LABELS))
    store, d = run(make_claim(attachments=["old.jpg", "../sample-claim/damage-left-side.svg",
                                           "../sample-claim/repair-estimate.txt"]), base_dir=workdir)
    assert any(s.code == "photo_before_incident" for s in store.fraud.details)
    assert d.route == "fraud_review"


# ---------------------------------------------------------------- zone de la photo


def test_photo_zone_contradicting_declaration(run, workdir):
    claim = make_claim(incident={"description": "Rear-end impact at a traffic light."})
    store, d = run(claim, base_dir=workdir)
    assert any(s.code == "image_zone_mismatch" for s in store.fraud.details)
    assert d.route == "fraud_review"


# ---------------------------------------------------------------- modele de vision (sans onnxruntime)


LABELS = {"damage_types": ["dent", "scratch", "glass_shatter"], "severity": ["minor", "moderate", "severe"]}


def test_vision_output_interpretation():
    out = vision_model.interpret(np.array([0.91, 0.2, 0.05]), np.array([0.1, 0.7, 0.2]), LABELS)
    assert out["damage_visible"] and out["damage_type"] == "dent" and out["severity"] == "moderate"
    out = vision_model.interpret(np.array([0.1, 0.2, 0.05]), np.array([0.6, 0.3, 0.1]), LABELS)
    assert not out["damage_visible"] and out["severity"] is None and out["confidence"] == pytest.approx(0.2)  # incertain, pas "intact"


def test_uncertain_vision_prediction_is_not_a_guess(run, workdir, monkeypatch):
    photo(workdir / "car.jpg")
    monkeypatch.setattr(image_agent, "analyse_photo", lambda p: vision_model.interpret(
        np.array([0.52, 0.3, 0.1]), np.array([0.4, 0.4, 0.2]), LABELS))
    _, d = run(make_claim(attachments=["car.jpg", "../sample-claim/repair-estimate.txt"]), base_dir=workdir)
    assert d.route == "human_review" and ErrorCode.LOW_QUALITY in codes(d)


def test_confident_vision_prediction_becomes_evidence(run, workdir, monkeypatch):
    photo(workdir / "car.jpg")
    monkeypatch.setattr(image_agent, "analyse_photo", lambda p: vision_model.interpret(
        np.array([0.93, 0.3, 0.1]), np.array([0.1, 0.8, 0.1]), LABELS))
    store, _ = run(make_claim(attachments=["car.jpg", "../sample-claim/repair-estimate.txt"]), base_dir=workdir)
    ev = store.find(field="image_damage")[0]
    assert ev.evidence_id == "ev-image-car" and ev.attributes["damage_type"] == "dent"
    assert ev.attributes["severity"] == "moderate" and ev.confidence == pytest.approx(0.93)


# ---------------------------------------------------------------- orchestration / evaluation


def test_parallel_and_sequential_give_the_same_decision(policies, retriever, official_claims):
    from conftest import SYN
    from vericlaim.pipeline import process_claim

    for raw in official_claims.values():
        s1, d1 = process_claim(raw, SYN, policies, retriever, parallel=True)
        s2, d2 = process_claim(raw, SYN, policies, retriever, parallel=False)
        assert s1.model_dump() == s2.model_dump()
        assert d1.model_dump(exclude={"timings_ms", "trace"}) == d2.model_dump(exclude={"timings_ms", "trace"})
        assert {t.stage for t in d1.trace} >= {"form_agent"}


def test_rule_path_and_confidence_are_explained(run, official_claims):
    _, d = run(official_claims["CLM-SYN-001"])
    assert [r.rule for r in d.rule_path] == [1, 2, 3, 4, 5, 6]
    assert [r.triggered for r in d.rule_path] == [False] * 5 + [True]
    parts = d.confidence_breakdown
    assert d.confidence == pytest.approx(round(parts["completeness"] * parts["extraction"] * parts["agreement"], 2))


def test_evaluation_on_holdout_reports_errors(tmp_path):
    report = evaluate_dir(HOLDOUT, CONTRACT, None)
    s = report["summary"]
    assert s["n_claims"] == 22 and s["invalid_citation_rate"] == 0 and s["decisions_without_citation"] == 0
    assert set(s["wrong_cases"]) <= {r["claim_id"] for r in report["cases"]}
    assert report["sensitivity"] and report["score_curve"]
