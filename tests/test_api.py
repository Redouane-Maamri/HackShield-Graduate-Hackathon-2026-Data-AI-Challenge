"""API FastAPI : boite de reception, dossier, simulation (what-if), revue humaine, fichiers."""

import pytest
from fastapi.testclient import TestClient

import api


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "REVIEWS_PATH", tmp_path / "reviews.json")  # n'ecrit pas dans var/
    return TestClient(api.app)


def test_inbox_lists_every_demo_claim(client):
    rows = client.get("/api/claims").json()
    ids = {r["claim_id"] for r in rows}
    assert {"CLM-SYN-001", "CLM-SYN-004", "CLM-DEMO-001", "CLM-HO-012"} <= ids
    assert next(r for r in rows if r["claim_id"] == "CLM-SYN-003")["review_status"] == "pending"


def test_case_view_contains_everything_the_ui_needs(client):
    c = client.get("/api/claims/CLM-SYN-001").json()
    assert c["decision"]["decision"] == "covered" and c["decision"]["eligible_amount_eur"] == 1550
    assert c["store"]["evidences"] and c["letter"].startswith("Objet")
    assert {"C-01", "C-05"} <= set(c["clauses"]) and c["decision"]["rule_path"]
    img = next(a for a in c["attachments"] if a["kind"] == "image")
    assert client.get(img["url"]).status_code == 200


def test_unknown_claim_is_404(client):
    assert client.get("/api/claims/NOPE").status_code == 404


def test_what_if_removing_the_estimate_sends_to_human_review(client):
    raw = client.get("/api/claims/CLM-SYN-001").json()["claim"]
    raw["attachments"] = [a for a in raw["attachments"] if not a.endswith(".txt")]
    res = client.post("/api/claims/process", json={"claim": raw, "dataset": "synthetic"}).json()
    assert res["decision"]["route"] == "human_review" and "C-03" in res["decision"]["citations"]


def test_review_actions_are_audited(client):
    r = client.post("/api/claims/CLM-SYN-003/review",
                    json={"action": "request_document", "handler": "A. Gestionnaire", "comment": "Photo datee"})
    assert r.status_code == 200 and r.json()["review_status"] == "request_document"
    audit = client.get("/api/reviews").json()["audit"]
    assert audit[-1]["system_route"] == "fraud_review" and audit[-1]["handler"] == "A. Gestionnaire"


def test_automatic_claims_cannot_be_overridden_by_review(client):
    r = client.post("/api/claims/CLM-SYN-001/review", json={"action": "reject", "handler": "X"})
    assert r.status_code == 409


def test_files_cannot_escape_data_dir(client):
    assert client.get("/files/..%2F..%2Fapi.py").status_code == 404
    assert client.get("/files/../api.py").status_code == 404


def test_metrics_endpoint(client):
    m = client.get("/api/metrics").json()
    assert "eval-holdout" in m and "synthetic-dataset" in m


# ------------------------------------------------------------------ depot en ligne (Nouveau dossier)

import base64  # noqa: E402

from conftest import SAMPLE  # noqa: E402


@pytest.fixture
def uploads(tmp_path, monkeypatch):
    """Les depots vont dans un dossier temporaire, jamais dans var/ ni dans l'index partage."""
    folder = tmp_path / "uploads"
    monkeypatch.setattr(api, "UPLOADS", folder)
    monkeypatch.setitem(api.DATASETS, "upload", {"dir": folder, "label": "Déposé en ligne"})
    monkeypatch.setattr(api, "INDEX", dict(api.INDEX))
    monkeypatch.setitem(api.LOADED, "upload", {**api.LOADED["upload"], "claims": []})
    return folder


def b64(path):
    return base64.b64encode(path.read_bytes()).decode()


def form(**overrides):
    body = {"policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-17", "incident_type": "collision",
            "description": "Choc lateral en stationnement, portiere avant gauche.", "estimated_amount_eur": 1850,
            "files": [{"name": "damage-left-side.svg", "content_base64": b64(SAMPLE / "damage-left-side.svg")},
                      {"name": "repair-estimate.txt", "content_base64": b64(SAMPLE / "repair-estimate.txt")}]}
    body.update(overrides)
    return body


def test_submitted_claim_goes_through_the_whole_chain(client, uploads):
    r = client.post("/api/claims/submit", json=form())
    assert r.status_code == 200
    c = r.json()
    assert c["claim_id"].startswith("CLM-WEB-") and c["dataset"] == "upload"
    assert (c["decision"]["decision"], c["decision"]["route"], c["decision"]["eligible_amount_eur"]) == \
        ("covered", "automatic", 1550)
    assert {"C-01", "C-05"} <= set(c["decision"]["citations"])
    # le dossier apparait dans la boite de reception et ses pieces sont consultables
    assert c["claim_id"] in {row["claim_id"] for row in client.get("/api/claims").json()}
    img = next(a for a in c["attachments"] if a["kind"] == "image")
    res = client.get(img["url"])
    assert res.status_code == 200
    assert "default-src 'none'" in res.headers["content-security-policy"]  # un SVG depose ne peut pas lancer de script


def test_submission_without_estimate_goes_to_human_review(client, uploads):
    files = form()["files"][:1]
    c = client.post("/api/claims/submit", json=form(files=files)).json()
    assert c["decision"]["route"] == "human_review" and "C-03" in c["decision"]["citations"]


def test_unsupported_but_accepted_format_is_flagged_not_crashed(client, uploads):
    files = form()["files"][:1] + [{"name": "devis.docx", "content_base64": base64.b64encode(b"PK fake").decode()}]
    c = client.post("/api/claims/submit", json=form(files=files)).json()
    assert c["decision"]["route"] == "human_review"
    assert any(e["code"] == "invalid_input" for e in c["decision"]["errors"])


def test_dangerous_file_types_are_refused(client, uploads):
    files = [{"name": "virus.exe", "content_base64": base64.b64encode(b"MZ").decode()}]
    assert client.post("/api/claims/submit", json=form(files=files)).status_code == 422
    assert not uploads.exists() or not any(uploads.iterdir())


def test_file_names_cannot_escape_the_upload_folder(client, uploads):
    files = [{"name": "../../evil.svg", "content_base64": b64(SAMPLE / "damage-left-side.svg")}]
    c = client.post("/api/claims/submit", json=form(files=files)).json()
    saved = [p for p in uploads.rglob("*") if p.is_file()]
    assert all(p.is_relative_to(uploads) for p in saved)
    assert c["claim"]["attachments"] == [f"{c['claim_id']}/evil.svg"]
    assert client.get("/uploads/../api.py").status_code == 404


def test_oversized_and_broken_files_are_refused(client, uploads, monkeypatch):
    monkeypatch.setattr(api, "MAX_FILE_BYTES", 10)
    assert client.post("/api/claims/submit", json=form()).status_code == 413
    broken = [{"name": "a.txt", "content_base64": "pas du base64 !"}]
    assert client.post("/api/claims/submit", json=form(files=broken)).status_code == 422


def test_unknown_policy_is_observable(client, uploads):
    c = client.post("/api/claims/submit", json=form(policy_id="POL-INCONNUE")).json()
    assert c["decision"]["route"] == "human_review"
    assert any(e["code"] == "invalid_input" for e in c["decision"]["errors"])


def test_policies_endpoint_feeds_the_form(client):
    ids = {p["policy_id"] for p in client.get("/api/policies").json()}
    assert "POL-SYN-AUTO-001" in ids


def test_theft_submission_is_processed(client, uploads):
    c = client.post("/api/claims/submit", json=form(incident_type="theft", files=[],
                                                    description="Vehicule vole la nuit.", estimated_amount_eur=15000))
    assert c.status_code == 200 and c.json()["decision"]["route"] == "human_review"
