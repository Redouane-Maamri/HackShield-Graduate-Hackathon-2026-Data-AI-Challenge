"""Tracabilite : citations existantes, citation inventee rejetee, arbitre aveugle, schema officiel."""

import json
import shutil

import jsonschema
import pytest

from vericlaim import arbiter
from vericlaim.models import ErrorCode, EvidenceStore
from vericlaim.pipeline import SCHEMA

from conftest import SAMPLE, make_claim

CASES = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]


@pytest.mark.parametrize("claim_id", CASES)
def test_every_citation_exists_in_store(claim_id, run, official_claims):
    store, d = run(official_claims[claim_id])
    assert d.citations
    assert arbiter.invalid_citations(d, store) == []


@pytest.mark.parametrize("claim_id", CASES)
def test_store_matches_official_schema(claim_id, run, official_claims):
    store, _ = run(official_claims[claim_id])
    jsonschema.validate(json.loads(store.model_dump_json()), SCHEMA)


def test_invented_citation_is_rejected(run, official_claims):
    store, d = run(official_claims["CLM-SYN-001"])
    forged = d.model_copy(update={"citations": d.citations + ["ev-image-does-not-exist", "C-99"]})
    checked = arbiter.enforce_citations(forged, store)
    assert checked.route == "human_review" and checked.decision == "undetermined"
    assert checked.errors[-1].code == ErrorCode.CITATION_INVALID
    assert "ev-image-does-not-exist" not in checked.citations


def test_decision_without_citation_is_rejected(run, official_claims):
    store, d = run(official_claims["CLM-SYN-001"])
    checked = arbiter.enforce_citations(d.model_copy(update={"citations": []}), store)
    assert checked.errors[-1].code == ErrorCode.CITATION_INVALID


def test_clause_not_retrieved_cannot_be_cited(run, official_claims):
    """Si la clause C-05 n'est pas dans l'EvidenceStore, l'arbitre ne peut pas l'utiliser."""
    store, _ = run(official_claims["CLM-SYN-001"])
    store.evidences = [e for e in store.evidences if e.evidence_id != "ev-contract-c-05"]
    d = arbiter.enforce_citations(arbiter.decide(store), store)
    assert d.route == "human_review"
    assert d.errors[-1].code == ErrorCode.CITATION_INVALID


def test_arbiter_is_blind(run, workdir):
    """L'arbitre rend la meme decision quand les pieces brutes n'existent plus."""
    store, d = run(make_claim(), base_dir=workdir)
    shutil.rmtree(workdir.parent / "sample-claim")  # plus aucune piece sur le disque
    replay = arbiter.enforce_citations(arbiter.decide(EvidenceStore.model_validate_json(store.model_dump_json())),
                                       store)
    assert replay.model_dump(exclude={"timings_ms", "trace"}) == d.model_dump(exclude={"timings_ms", "trace"})


def test_arbiter_signature_takes_only_the_store():
    import inspect

    params = inspect.signature(arbiter.decide).parameters
    assert list(params)[0] == "store"
    # Les seuls autres parametres sont des seuils numeriques (analyse de sensibilite), jamais des pieces.
    assert all(isinstance(p.default, float) for name, p in params.items() if name != "store")
