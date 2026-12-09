"""Orchestrateur deterministe : c'est du code, pas un modele, qui decide des etapes.

intake -> agents (formulaire, documents, images, police) -> EvidenceStore
       -> coherence -> fraude -> clauses du contrat -> validation du schema
       -> arbitre aveugle -> controle des citations -> Decision

Un agent qui plante ne fait pas planter la chaine : son echec devient une
PipelineError visible dans la sortie, et l'arbitre envoie le dossier en revue.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import jsonschema

from vericlaim import arbiter, consistency, contract, fraud
from vericlaim.agents import document_agent, form_agent, image_agent, policy_agent
from vericlaim.intake import normalize_claim
from vericlaim.models import Decision, ErrorCode, EvidenceStore, PipelineError, Policy

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "contracts" / "evidence-store.schema.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _invalid_input_decision(claim_id: str, errors: list[PipelineError]) -> Decision:
    return Decision(claim_id=claim_id, decision="undetermined", route="human_review", fraud_score=0.0,
                    fraud_risk="unknown", citations=[], confidence=0.0, needs_human_review=True,
                    explanation="Dossier invalide, aucune decision automatique : "
                                + "; ".join(e.message for e in errors),
                    errors=errors)


def process_claim(raw: dict, base_dir: str | Path, policies: dict[str, Policy],
                  retriever: contract.ClauseRetriever) -> tuple[EvidenceStore | None, Decision]:
    timings: dict[str, float] = {}
    t = time.perf_counter()

    def lap(name: str) -> None:
        nonlocal t
        now = time.perf_counter()
        timings[name] = round((now - t) * 1000, 2)
        t = now

    claim, inline_policy, errors = normalize_claim(raw, base_dir)
    lap("intake")
    claim_id = str(raw.get("claim_id", "UNKNOWN")) if isinstance(raw, dict) else "UNKNOWN"
    if claim is None:
        return None, _invalid_input_decision(claim_id, errors)

    store = EvidenceStore(claim_id=claim.claim_id, errors=errors)

    def safe(stage: str, fn, *args):
        try:
            return fn(*args)
        except Exception as exc:  # un agent en echec reste observable
            store.errors.append(PipelineError(code=ErrorCode.EXTRACTION_FAILED, stage=stage,
                                              message=f"Echec de l'agent ({type(exc).__name__}: {exc})."))
            return None

    store.evidences += safe("form_agent", form_agent.run, claim) or []
    for att in claim.attachments:
        path = Path(claim.base_dir) / att.path
        agent = {"document": document_agent, "image": image_agent}.get(att.kind)
        if agent is None:
            continue
        result = safe(agent.__name__.rsplit(".", 1)[-1], agent.run, path, att.path)
        if result:
            evs, errs = result
            known = store.ids()
            store.evidences += [e for e in evs if e.evidence_id not in known]
            store.errors += errs
    lap("agents")

    policy = inline_policy or policies.get(claim.policy_id or "")
    if policy:
        store.evidences += policy_agent.run(policy)
    else:
        store.errors.append(PipelineError(code=ErrorCode.INVALID_INPUT, stage="policy_agent",
                                          message=f"Police inconnue : {claim.policy_id}."))
    lap("policy")

    store.consistency, issues, missing = consistency.audit(store)
    store.fraud = fraud.score(store, issues, claim.declared_at)
    lap("consistency_fraud")

    queries = contract.build_queries(store, missing, [i.code for i in issues])
    contract.add_clause_evidence(store, retriever, queries)
    lap("contract")

    # Le store doit respecter le contrat d'interface officiel avant d'aller a l'arbitre.
    try:
        jsonschema.validate(json.loads(store.model_dump_json()), SCHEMA)
        store = EvidenceStore.model_validate_json(store.model_dump_json())
    except (jsonschema.ValidationError, ValueError) as exc:
        store.errors.append(PipelineError(code=ErrorCode.EXTRACTION_FAILED, stage="schema",
                                          message=f"EvidenceStore invalide : {exc}"))
        return store, _invalid_input_decision(claim.claim_id, store.errors)

    # Arbitre aveugle : il ne recoit qu'une copie serialisee de l'EvidenceStore.
    blind_input = EvidenceStore.model_validate_json(store.model_dump_json())
    decision = arbiter.enforce_citations(arbiter.decide(blind_input), store)
    lap("arbiter")

    decision.timings_ms = timings
    decision.timings_ms["total"] = round(sum(timings.values()), 2)
    return store, decision
