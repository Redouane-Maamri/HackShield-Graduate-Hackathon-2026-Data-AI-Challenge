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
6. sinon                                          -> covered, devis - franchise (C-01, C-05) ;
   sans piece qui etablit le montant (vol sans devis) -> revue humaine (C-03)
"""

from __future__ import annotations

from vericlaim.consistency import REQUIRED, missing_evidence
from vericlaim.fraud import COVERAGE_FOR_TYPE, REVIEW_THRESHOLD, risk_level
from vericlaim.models import Decision, ErrorCode, EvidenceStore, PipelineError, RuleStep

BLOCKING = {ErrorCode.INVALID_INPUT, ErrorCode.LOW_QUALITY, ErrorCode.EXTRACTION_FAILED}
MIN_AUTO_CONFIDENCE = 0.7
DOUBT_THRESHOLD = 0.3  # >= : revue humaine (doute faible)
COVERED_LABEL = {"collision": "Collision couverte", "glass": "Bris de glace couvert", "theft": "Vol couvert"}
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


def _confidence(completeness: float, extraction: float, agreement: float) -> tuple[float, dict]:
    """Confiance = completude x qualite d'extraction x accord des signaux (formule documentee).

    - completude : part des pieces exigees (C-03) presentes pour ce type de sinistre ;
    - extraction : plus faible confiance parmi les preuves d'agents (formulaire, devis, image)
      sur lesquelles repose la conclusion ;
    - accord : 1 - score de fraude pour une decision automatique ; pour une revue, la force
      du motif de revue (score de fraude, ou 0.6 pour un doute faible).
    """
    value = round(max(0.0, min(1.0, completeness * extraction * agreement)), 2)
    return value, {"completeness": round(completeness, 3), "extraction": round(extraction, 3),
                   "agreement": round(agreement, 3)}


def _extraction(evidences) -> float:
    agent = [e.confidence for e in evidences if e is not None and e.source_type in ("form", "pdf", "image")]
    return min(agent) if agent else 1.0


def decide(store: EvidenceStore, review_threshold: float = REVIEW_THRESHOLD,
           doubt_threshold: float = DOUBT_THRESHOLD) -> Decision:
    """Applique les 6 regles dans l'ordre. Les seuils sont parametrables pour l'analyse de sensibilite."""
    store = EvidenceStore.model_validate(store.model_dump())  # entree = contenu valide uniquement
    fraud = store.fraud
    path: list[RuleStep] = []
    base = {"claim_id": store.claim_id, "fraud_score": fraud.score, "fraud_signals": fraud.signals,
            "errors": list(store.errors), "rule_path": path}

    def step(rule: int, label: str, triggered: bool, detail: str = "") -> None:
        path.append(RuleStep(rule=rule, label=label, triggered=triggered, detail=detail))

    type_ev = _one(store, "incident_type")
    cov_ev = _one(store, "policy_coverage")
    date_ev = _one(store, "incident_date")
    period_ev = _one(store, "policy_period")
    ded_ev = _one(store, "policy_deductible")
    estimate_ev = _one(store, "estimate_amount")
    damage_imgs = [e for e in store.find(field="image_damage") if e.attributes.get("damage_visible")]
    issue_codes = {s.code for s in fraud.details}
    period_issue = any(i.startswith("[outside_policy_period]") for i in store.consistency.issues)
    missing = missing_evidence(store)
    incident_type = type_ev.attributes["incident_type"] if type_ev else None
    required = REQUIRED.get(incident_type or "", ["description"])
    completeness = (len(required) - len([m for m in missing if m in required])) / len(required)

    # 1. Garantie absente pour ce type de sinistre.
    label1 = "Le type de sinistre est couvert par la police"
    if type_ev and cov_ev and type_ev.confidence >= MIN_AUTO_CONFIDENCE:
        needed = COVERAGE_FOR_TYPE.get(incident_type)
        if needed is None or needed not in cov_ev.attributes["coverage"]:
            step(1, label1, True, f"'{incident_type}' absent des garanties {cov_ev.attributes['coverage']}")
            cites = _ids(type_ev, cov_ev)
            reason = f"le type de sinistre '{incident_type}' n'est couvert par aucune garantie de la police"
            if incident_type == "mechanical_failure":
                cites += _clause(store, "C-02")
                reason = "une panne mecanique sans collision assuree est exclue (clause C-02)"
            conf, parts = _confidence(1.0, _extraction([type_ev, cov_ev]), 1.0)
            return Decision(**base, decision="not_covered", route="automatic", fraud_risk=risk_level(fraud.score),
                            citations=cites, confidence=conf, confidence_breakdown=parts,
                            needs_human_review=False, explanation=f"Non couvert : {reason}.")
        step(1, label1, False, f"'{incident_type}' -> garantie {needed} presente")
    else:
        step(1, label1, False, "type de sinistre ou garanties non etablis avec assez de confiance")

    # 2. Hors periode de validite.
    label2 = "Le sinistre est dans la periode de validite (C-01)"
    if period_issue and date_ev and period_ev:
        step(2, label2, True, f"{date_ev.attributes['incident_date']} hors "
                              f"{period_ev.attributes['effective_from']} - {period_ev.attributes['effective_to']}")
        conf, parts = _confidence(1.0, _extraction([date_ev, period_ev]), 1.0)
        return Decision(**base, decision="not_covered", route="automatic", fraud_risk=risk_level(fraud.score),
                        citations=_ids(date_ev, period_ev) + _clause(store, "C-01"), confidence=conf,
                        confidence_breakdown=parts, needs_human_review=False,
                        explanation="Non couvert : le sinistre est survenu hors de la periode de validite "
                                    "de la police (clause C-01).")
    step(2, label2, False, "date dans la periode" if date_ev and period_ev else "date ou periode inconnue")

    # 3. Pieces illisibles ou manquantes : on n'invente pas de conclusion.
    label3 = "Toutes les pieces exigees sont presentes et lisibles (C-03)"
    blocking = [e for e in store.errors if e.code in BLOCKING]
    if blocking or missing:
        problems = [PIECE_LABELS.get(m, m) + " manquant(e)" for m in missing]
        problems += [f"{e.message}" for e in blocking]
        step(3, label3, True, "; ".join(problems))
        present = _ids(_one(store, "description"), date_ev, type_ev)
        conf, parts = _confidence(completeness, _extraction([_one(store, "description"), date_ev, type_ev]), 1.0)
        return Decision(**base, decision="undetermined", route="human_review", fraud_risk="unknown",
                        citations=present + _clause(store, "C-03"), confidence=conf, confidence_breakdown=parts,
                        needs_human_review=True,
                        explanation="Revue humaine : " + "; ".join(problems) + ". Une piece manquante ne prouve "
                                    "pas une fraude (clause C-03) ; le risque de fraude n'est pas evalue.")
    step(3, label3, False, "dossier complet")

    signal_ids = sorted({i for s in fraud.details for i in s.evidence_ids})
    signal_evs = [store.get(i) for i in signal_ids]

    # 4. Contradictions materielles ou risque eleve.
    label4 = f"Contradiction materielle ou score de fraude >= {review_threshold} (C-04)"
    if store.consistency.status == "inconsistent" or fraud.score >= review_threshold:
        step(4, label4, True, f"score {fraud.score:.2f}, signaux : {', '.join(sorted(issue_codes))}")
        conf, parts = _confidence(completeness, _extraction(signal_evs), max(fraud.score, 0.5))
        return Decision(**base, decision="undetermined", route="fraud_review", fraud_risk=risk_level(fraud.score),
                        citations=signal_ids + _clause(store, "C-01") + _clause(store, "C-04"),
                        confidence=conf, confidence_breakdown=parts, needs_human_review=True,
                        explanation="Revue fraude : contradictions materielles entre les pieces "
                                    f"({', '.join(sorted(issue_codes))}). Ces signaux ne constituent pas "
                                    "une preuve de fraude (clause C-04) ; un gestionnaire doit verifier.")
    step(4, label4, False, f"score {fraud.score:.2f}, aucune contradiction materielle")

    # 5. Doute faible.
    label5 = f"Doute faible : dossier ambigu ou score >= {doubt_threshold}"
    conflict = type_ev.attributes.get("described_type") if type_ev else None
    if conflict:
        step(5, label5, True, f"type declare '{incident_type}', description evoquant '{conflict}'")
        desc_ev = _one(store, "description")
        conf, parts = _confidence(completeness, _extraction([type_ev, desc_ev]), 0.5)
        return Decision(**base, decision="undetermined", route="human_review", fraud_risk=risk_level(fraud.score),
                        citations=_ids(type_ev, desc_ev) + _clause(store, "C-01"), confidence=conf,
                        confidence_breakdown=parts, needs_human_review=True,
                        explanation=f"Revue humaine : le type declare ({incident_type}) ne correspond pas a la "
                                    f"description, qui evoque plutot : {conflict}. La garantie applicable depend "
                                    "de l'evenement reel (clause C-01) ; un gestionnaire doit le qualifier.")
    if store.consistency.status == "ambiguous" or fraud.score >= doubt_threshold:
        step(5, label5, True, ", ".join(sorted(issue_codes)) or "dossier ambigu")
        conf, parts = _confidence(completeness, _extraction(signal_evs), 0.6)
        return Decision(**base, decision="undetermined", route="human_review", fraud_risk=risk_level(fraud.score),
                        citations=signal_ids + _clause(store, "C-01"), confidence=conf, confidence_breakdown=parts,
                        needs_human_review=True,
                        explanation="Revue humaine : le dommage n'est pas clairement coherent avec l'evenement "
                                    f"declare ({', '.join(sorted(issue_codes)) or 'dossier ambigu'}), condition "
                                    "de la clause C-01.")
    step(5, label5, False, "aucun doute")

    # 6. Couvert... a condition qu'une piece etablisse le montant (C-03, C-05). Un vol ou un sinistre
    # declare sans devis ni expertise n'a pas de montant verifiable : on ne paie pas un chiffre declare.
    label6 = "Le montant eligible est etabli par une piece (devis ou expertise)"
    if estimate_ev is None:
        step(6, label6, True, "aucun devis ni montant extrait d'une piece")
        present = _ids(_one(store, "description"), date_ev, type_ev, cov_ev)
        conf, parts = _confidence(completeness, _extraction([_one(store, "description"), date_ev, type_ev]), 0.6)
        return Decision(**base, decision="undetermined", route="human_review", fraud_risk=risk_level(fraud.score),
                        citations=present + _clause(store, "C-03"), confidence=conf, confidence_breakdown=parts,
                        needs_human_review=True,
                        explanation="Revue humaine : la garantie s'applique, mais aucune piece (devis, expertise) "
                                    "n'etablit le montant a indemniser ; le montant declare par l'assure ne suffit "
                                    "pas (clause C-03). Un gestionnaire doit obtenir une evaluation.")

    deductible = ded_ev.attributes["deductible_eur"] if ded_ev else 0
    amount = estimate_ev.attributes["amount_eur"]
    eligible = max(0.0, amount - deductible)
    cited = [date_ev, estimate_ev, cov_ev, ded_ev, period_ev, *damage_imgs[:1]]
    extraction = min(e.confidence for e in cited if e is not None)
    confidence, parts = _confidence(completeness, extraction, 1 - fraud.score)
    step(6, "Couvert : montant eligible = devis - franchise (C-01, C-05)", True,
         f"{amount:g} - {deductible:g} = {eligible:g} EUR")
    decision = Decision(**base, decision="covered", route="automatic", fraud_risk=risk_level(fraud.score),
                        eligible_amount_eur=eligible,
                        citations=_ids(*cited) + _clause(store, "C-01") + _clause(store, "C-05"),
                        confidence=confidence, confidence_breakdown=parts, needs_human_review=False,
                        explanation=f"{COVERED_LABEL.get(incident_type, 'Sinistre couvert')}. Montant eligible = devis {amount:g} EUR - franchise "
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
