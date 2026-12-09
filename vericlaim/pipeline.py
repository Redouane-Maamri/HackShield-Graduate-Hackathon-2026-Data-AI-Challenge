"""Orchestrateur deterministe : c'est du code, pas un modele, qui decide des etapes.

intake -> agents specialistes EN PARALLELE (formulaire, chaque document, chaque image)
       -> police -> historique (photo reutilisee) -> EvidenceStore
       -> coherence -> fraude -> clauses du contrat -> validation du schema
       -> arbitre aveugle -> controle des citations -> Decision

- Les agents sont independants (chacun lit ses pieces et rend des preuves) : ils
  tournent dans un pool de threads. L'ordre des preuves reste deterministe (on
  fusionne dans l'ordre des pieces, pas dans l'ordre d'arrivee).
- Un agent qui plante ne fait pas planter la chaine : son echec devient une
  PipelineError visible dans la sortie, et l'arbitre envoie le dossier en revue.
- Chaque etape et chaque agent sont chronometres (`timings_ms`, `trace`).
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import jsonschema

from vericlaim import arbiter, consistency, contract, fraud, history
from vericlaim.agents import document_agent, form_agent, image_agent, policy_agent
from vericlaim.intake import normalize_claim
from vericlaim.models import Decision, ErrorCode, EvidenceStore, PipelineError, Policy, RuleStep, TraceStep

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "contracts" / "evidence-store.schema.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA)  # construit une fois (40 ms par dossier sinon)
MAX_WORKERS = 6
_POOL = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="vericlaim-agent")
_NO_HISTORY = history.HistoryIndex()


def _invalid_input_decision(claim_id: str, errors: list[PipelineError]) -> Decision:
    return Decision(claim_id=claim_id, decision="undetermined", route="human_review", fraud_score=0.0,
                    fraud_risk="unknown", citations=[], confidence=0.0, needs_human_review=True,
                    explanation="Dossier invalide, aucune decision automatique : "
                                + "; ".join(e.message for e in errors),
                    errors=errors, rule_path=[RuleStep(rule=0, label="Dossier recevable", triggered=True,
                                                                detail="dossier invalide -> revue humaine")])


def _timed(fn, *args):
    t0 = time.perf_counter()
    try:
        return fn(*args), None, (time.perf_counter() - t0) * 1000
    except Exception as exc:  # un agent en echec reste observable
        return None, exc, (time.perf_counter() - t0) * 1000


def process_claim(raw: dict, base_dir: str | Path, policies: dict[str, Policy],
                  retriever: contract.ClauseRetriever,
                  history_index: history.HistoryIndex | None = None,
                  parallel: bool = True) -> tuple[EvidenceStore | None, Decision]:
    timings: dict[str, float] = {}
    trace: list[TraceStep] = []
    t_start = time.perf_counter()
    t = t_start

    def lap(name: str) -> None:
        nonlocal t
        now = time.perf_counter()
        timings[name] = round((now - t) * 1000, 2)
        t = now

    claim, inline_policy, errors = normalize_claim(raw, base_dir)
    lap("intake")
    claim_id = str(raw.get("claim_id", "UNKNOWN")) if isinstance(raw, dict) else "UNKNOWN"
    if claim is None:
        d = _invalid_input_decision(claim_id, errors)
        d.timings_ms = {**timings, "total": timings["intake"]}
        return None, d

    store = EvidenceStore(claim_id=claim.claim_id, errors=errors)

    # ---- agents specialistes, en parallele
    jobs = [("form_agent", "formulaire", form_agent.run, (claim,), False)]
    for att in claim.attachments:
        agent = {"document": document_agent, "image": image_agent}.get(att.kind)
        if agent is not None:
            name = agent.__name__.rsplit(".", 1)[-1]
            jobs.append((name, att.path, agent.run, (Path(claim.base_dir) / att.path, att.path), True))
    t_agents = time.perf_counter()
    if parallel and len(jobs) > 1:
        futures = [_POOL.submit(_timed, fn, *args) for _, _, fn, args, _ in jobs]
        results = [f.result() for f in futures]
    else:
        results = [_timed(fn, *args) for _, _, fn, args, _ in jobs]
    for (stage, ref, _, _, returns_errors), (result, exc, ms) in zip(jobs, results):
        n_ev, status = 0, "ok"
        if exc is not None:
            status = "error"
            store.errors.append(PipelineError(code=ErrorCode.EXTRACTION_FAILED, stage=stage, source_ref=ref,
                                              message=f"Echec de l'agent ({type(exc).__name__}: {exc})."))
        elif result is not None:
            evs, errs = result if returns_errors else (result, [])
            known = store.ids()
            new = [e for e in evs if e.evidence_id not in known]
            store.evidences += new
            store.errors += errs
            n_ev = len(new)
            status = "warning" if errs else "ok"
        trace.append(TraceStep(stage=stage, target=ref, ms=round(ms, 2), evidences=n_ev, status=status,
                               start_ms=round((t_agents - t_start) * 1000, 2)))
    lap("agents")

    policy = inline_policy or policies.get(claim.policy_id or "")
    if policy:
        store.evidences += policy_agent.run(policy)
    else:
        store.errors.append(PipelineError(code=ErrorCode.INVALID_INPUT, stage="policy_agent",
                                          message=f"Police inconnue : {claim.policy_id}."))
    store.evidences += history.check(store, history_index or _NO_HISTORY)
    lap("policy_history")

    store.consistency, issues, missing = consistency.audit(store)
    store.fraud = fraud.score(store, issues, claim.declared_at)
    lap("consistency_fraud")

    queries = contract.build_queries(store, missing, [i.code for i in issues])
    contract.add_clause_evidence(store, retriever, queries)
    lap("contract")

    # Le store doit respecter le contrat d'interface officiel avant d'aller a l'arbitre.
    try:
        payload = json.loads(store.model_dump_json())
        VALIDATOR.validate(payload)
        store = EvidenceStore.model_validate(payload)
    except (jsonschema.ValidationError, ValueError) as exc:
        store.errors.append(PipelineError(code=ErrorCode.EXTRACTION_FAILED, stage="schema",
                                          message=f"EvidenceStore invalide : {exc}"))
        return store, _invalid_input_decision(claim.claim_id, store.errors)
    lap("schema")

    # Arbitre aveugle : il ne recoit qu'une copie serialisee de l'EvidenceStore.
    blind_input = EvidenceStore.model_validate(payload)
    try:
        decision = arbiter.enforce_citations(arbiter.decide(blind_input), store)
    except Exception as exc:  # filet de securite : un cas non prevu part en revue, il ne fait jamais planter le service
        store.errors.append(PipelineError(code=ErrorCode.NEEDS_HUMAN_REVIEW, stage="arbiter",
                                          message=f"Cas non prevu par les regles ({type(exc).__name__}: {exc})."))
        decision = _invalid_input_decision(claim.claim_id, store.errors)
        decision.explanation = ("Revue humaine : cas non prevu par les regles de l'arbitre, aucune decision "
                                "automatique. " + "; ".join(e.message for e in store.errors))
    lap("arbiter")

    decision.timings_ms = timings
    decision.timings_ms["total"] = round((time.perf_counter() - t_start) * 1000, 2)
    decision.trace = trace
    return store, decision
