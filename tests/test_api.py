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
