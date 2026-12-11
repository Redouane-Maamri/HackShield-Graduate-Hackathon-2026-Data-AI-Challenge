import json
import shutil
from pathlib import Path

import pytest

from vericlaim.contract import ClauseRetriever, load_clauses
from vericlaim.intake import load_policies
from vericlaim.pipeline import process_claim

ROOT = Path(__file__).resolve().parents[1]
SYN = ROOT / "data" / "synthetic-dataset"
SAMPLE = ROOT / "data" / "sample-claim"


@pytest.fixture(scope="session")
def policies():
    return load_policies(SYN / "policies.json")


@pytest.fixture(scope="session")
def retriever():
    return ClauseRetriever(load_clauses(SYN / "contracts" / "auto-policy-synthetic.md"))


@pytest.fixture(scope="session")
def official_claims():
    return {c["claim_id"]: c for c in json.loads((SYN / "claims.json").read_text())}


@pytest.fixture(scope="session")
def expected():
    return {e["claim_id"]: e for e in json.loads((SYN / "expected-results.json").read_text())}


@pytest.fixture
def run(policies, retriever):
    """Traite un dossier brut ; base_dir = dossier synthetique par defaut."""
    def _run(raw, base_dir=SYN):
        return process_claim(raw, base_dir, policies, retriever)
    return _run


@pytest.fixture
def workdir(tmp_path):
    """Copie isolee des pieces, pour les modifier ou les supprimer sans toucher au depot."""
    shutil.copytree(SAMPLE, tmp_path / "sample-claim")
    (tmp_path / "case").mkdir()
    return tmp_path / "case"


def make_claim(**overrides):
    """Dossier de collision complet et valide (variante de CLM-SYN-001)."""
    claim = {
        "claim_id": "CLM-TEST-001",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-17", "type": "collision", "description": "Lateral impact while parking."},
        "estimated_amount_eur": 1850,
        "attachments": ["../sample-claim/damage-left-side.svg", "../sample-claim/repair-estimate.txt"],
        "reported_by": "policyholder",
    }
    for key, value in overrides.items():
        if key == "incident":
            claim["incident"] = {**claim["incident"], **value}
        else:
            claim[key] = value
    return claim


@pytest.fixture(autouse=True)
def _no_local_vision_model(monkeypatch, tmp_path):
    """Les tests ne dependent pas d'un modele present dans models/ (ignore par git) :
    par defaut, aucun modele de vision. Un test qui en veut un le fournit lui-meme."""
    monkeypatch.setenv("VERICLAIM_VISION_MODEL", str(tmp_path / "no-model.onnx"))
