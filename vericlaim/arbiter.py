"""Arbitre aveugle : decide a partir de l'EvidenceStore SEUL.

- Il ne recoit ni le dossier brut ni les pieces : sa seule entree est un
  EvidenceStore valide (voir `decide`). Le test `test_arbiter_is_blind` le
  fait tourner pieces supprimees du disque.
- Chaque decision cite des `evidence_id` et des clauses `C-xx`. Le validateur
  (`enforce_citations`) rejette toute citation absente de l'EvidenceStore et
  renvoie alors le dossier en revue humaine avec l'erreur `citation_invalid`.

Ordre des regles (la premiere qui s'applique gagne) :
1. type de sinistre non couvert par la police     -> not_covered (C-02 si panne mecanique)
2. sinistre hors periode de validite              -> not_covered (C-01)
3. piece illisible / manquante                    -> revue humaine (C-03), fraude "unknown"
4. contradictions materielles ou score >= 0.5     -> revue fraude (C-01, C-04)
5. doute faible (score >= 0.3, dossier ambigu)    -> revue humaine (C-01)
6. sinon                                          -> covered, devis - franchise (C-01, C-05)
"""

from __future__ import annotations

from vericlaim.consistency import missing_evidence
from vericlaim.fraud import COVERAGE_FOR_TYPE, REVIEW_THRESHOLD, risk_level
from vericlaim.models import Decision, ErrorCode, EvidenceStore, PipelineError

BLOCKING = {ErrorCode.INVALID_INPUT, ErrorCode.LOW_QUALITY, ErrorCode.EXTRACTION_FAILED}
MIN_AUTO_CONFIDENCE = 0.7
PIECE_LABELS = {
    "description": "description du sinistre",
    "repair_estimate": "devis de reparation",
    "damage_image": "photo du dommage",
    "incident_type": "type de sinistre",
}


def _one(store: EvidenceStore, field_name: str):
    found = store.find(field=field_name)
    return found[0] if found else None


def _ids(*evidences) -> list[str]:
    return [e.evidence_id for e in evidences if e is not None]


def _clause(store: EvidenceStore, clause_id: str) -> list[str]:
    """Cite la clause ET sa preuve contrat. Si la clause n'a pas ete retrouvee,
    on la cite quand meme : le validateur la rejettera (pas de citation inventee
    qui passe en silence)."""
    ev = f"ev-contract-{clause_id.lower()}"
    return [clause_id, ev]


def decide(store: EvidenceStore) -> Decision:
    store = EvidenceStore.model_validate(store.model_dump())  # entree = contenu valide uniquement
    fraud = store.fraud
    base = {"claim_id": store.claim_id, "fraud_score": fraud.score, "fraud_signals": fraud.signals,
            "errors": list(store.errors)}

    type_ev = _one(store, "incident_type")
    cov_ev = _one(store, "policy_coverage")
    date_ev = _one(store, "incident_date")
    period_ev = _one(store, "policy_period")
    ded_ev = _one(store, "policy_deductible")
    estimate_ev = _one(store, "estimate_amount")
    damage_imgs = [e for e in store.find(field="image_damage") if e.attributes.get("damage_visible")]
    issue_codes = {s.code for s in fraud.details}
    period_issue = any(i.startswith("[outside_policy_period]") for i in store.consistency.issues)

    # 1. Garantie absente pour ce type de sinistre.
    if type_ev and cov_ev and type_ev.confidence >= MIN_AUTO_CONFIDENCE:
        incident_type = type_ev.attributes["incident_type"]
        needed = COVERAGE_FOR_TYPE.get(incident_type)
        if needed is None or needed not in cov_ev.attributes["coverage"]:
            cites = _ids(type_ev, cov_ev)
            reason = f"le type de sinistre '{incident_type}' n'est couvert par aucune garantie de la police"
            if incident_type == "mechanical_failure":
                cites += _clause(store, "C-02")
                reason = "une panne mecanique sans collision assuree est exclue (clause C-02)"
            return Decision(**base, decision="not_covered", route="automatic", fraud_risk=risk_level(fraud.score),
                            citations=cites, confidence=round(min(type_ev.confidence, cov_ev.confidence), 2),
                            needs_human_review=False,
                            explanation=f"Non couvert : {reason}.")

    # 2. Hors periode de validite.
    if period_issue and date_ev and period_ev:
        return Decision(**base, decision="not_covered", route="automatic", fraud_risk=risk_level(fraud.score),
                        citations=_ids(date_ev, period_ev) + _clause(store, "C-01"), confidence=0.95,
                        needs_human_review=False,
                        explanation="Non couvert : le sinistre est survenu hors de la periode de validite "
                                    "de la police (clause C-01).")

    # 3. Pieces illisibles ou manquantes : on n'invente pas de conclusion.
    blocking = [e for e in store.errors if e.code in BLOCKING]
    missing = missing_evidence(store)
    if blocking or missing:
        problems = [PIECE_LABELS.get(m, m) + " manquant(e)" for m in missing]
        problems += [f"{e.message}" for e in blocking]
        present = _ids(_one(store, "description"), date_ev, type_ev)
        return Decision(**base, decision="undetermined", route="human_review", fraud_risk="unknown",
                        citations=present + _clause(store, "C-03"), confidence=0.5, needs_human_review=True,
                        explanation="Revue humaine : " + "; ".join(problems) + ". Une piece manquante ne prouve "
                                    "pas une fraude (clause C-03) ; le risque de fraude n'est pas evalue.")

    signal_ids = sorted({i for s in fraud.details for i in s.evidence_ids})

    # 4. Contradictions materielles ou risque eleve.
    if store.consistency.status == "inconsistent" or fraud.score >= REVIEW_THRESHOLD:
        return Decision(**base, decision="undetermined", route="fraud_review", fraud_risk=risk_level(fraud.score),
                        citations=signal_ids + _clause(store, "C-01") + _clause(store, "C-04"),
                        confidence=round(fraud.score, 2), needs_human_review=True,
                        explanation="Revue fraude : contradictions materielles entre les pieces "
                                    f"({', '.join(sorted(issue_codes))}). Ces signaux ne constituent pas "
                                    "une preuve de fraude (clause C-04) ; un gestionnaire doit verifier.")

    # 5. Doute faible.
    if store.consistency.status == "ambiguous" or fraud.score >= 0.3:
        return Decision(**base, decision="undetermined", route="human_review", fraud_risk=risk_level(fraud.score),
                        citations=signal_ids + _clause(store, "C-01"), confidence=0.6, needs_human_review=True,
                        explanation="Revue humaine : le dommage n'est pas clairement coherent avec l'evenement "
                                    f"declare ({', '.join(sorted(issue_codes)) or 'dossier ambigu'}), condition "
                                    "de la clause C-01.")

    # 6. Couvert.
    deductible = ded_ev.attributes["deductible_eur"] if ded_ev else 0
    amount = estimate_ev.attributes["amount_eur"]
    eligible = max(0.0, amount - deductible)
    cited = [date_ev, estimate_ev, cov_ev, ded_ev, period_ev, *damage_imgs[:1]]
    confidence = min(e.confidence for e in cited if e is not None) * (1 - fraud.score)
    decision = Decision(**base, decision="covered", route="automatic", fraud_risk=risk_level(fraud.score),
                        eligible_amount_eur=eligible,
                        citations=_ids(*cited) + _clause(store, "C-01") + _clause(store, "C-05"),
                        confidence=round(confidence, 2), needs_human_review=False,
                        explanation=f"Collision couverte. Montant eligible = devis {amount:g} EUR - franchise "
                                    f"{deductible:g} EUR = {eligible:g} EUR (clauses C-01 et C-05).")
    if confidence < MIN_AUTO_CONFIDENCE:
        decision.route, decision.needs_human_review = "human_review", True
        decision.explanation += f" Confiance {confidence:.2f} < {MIN_AUTO_CONFIDENCE} : validation humaine requise."
    return decision


def invalid_citations(decision: Decision, store: EvidenceStore) -> list[str]:
    known_ev, known_clauses = store.ids(), store.clause_ids()
    bad = [c for c in decision.citations
           if (c.startswith("ev-") and c not in known_ev)
           or (c.startswith("C-") and c not in known_clauses)
           or not (c.startswith("ev-") or c.startswith("C-"))]
    return bad


def enforce_citations(decision: Decision, store: EvidenceStore) -> Decision:
    """Rejette explicitement une decision qui cite une preuve inexistante."""
    bad = invalid_citations(decision, store)
    if not bad and decision.citations:
        return decision
    reason = f"citations inexistantes : {bad}" if bad else "decision sans aucune citation"
    return decision.model_copy(update={
        "decision": "undetermined", "route": "human_review", "needs_human_review": True,
        "eligible_amount_eur": None, "confidence": 0.0,
        "citations": [c for c in decision.citations if c not in bad],
        "errors": decision.errors + [PipelineError(code=ErrorCode.CITATION_INVALID, stage="arbiter",
                                                   message=f"Decision rejetee : {reason}.")],
        "explanation": f"Decision automatique rejetee ({reason}). Proposition initiale : "
                       f"{decision.decision} - {decision.explanation}",
    })
