"""Agregateur fraude : transforme contradictions et indices en un score explicable.

Formule ("OU bruite") : score = 1 - produit(1 - poids_i).
- chaque signal a un poids fixe et documente (table WEIGHTS) ;
- plusieurs signaux faibles s'additionnent sans jamais depasser 1 ;
- chaque signal pointe vers les preuves qui l'ont declenche.

Le score mesure un **risque de paiement injustifie**, pas une culpabilite :
si le contrat exclut deja le sinistre, aucun paiement n'est en jeu et le score
est ramene a 0 (les signaux restent affiches pour l'audit). Un score eleve
envoie le dossier a un humain ; il ne prouve jamais une fraude (clause C-04).
"""

from __future__ import annotations

from datetime import date

from vericlaim.consistency import Issue
from vericlaim.models import EvidenceStore, Fraud, FraudSignal

WEIGHTS = {
    "estimate_before_incident": 0.45,
    "amount_mismatch": 0.35,
    "amount_mismatch_x2": 0.45,  # montant declare > 2x le devis (ou inverse)
    "zone_mismatch": 0.25,
    "image_zone_mismatch": 0.35,
    "photo_reused": 0.50,
    "photo_before_incident": 0.45,
    "damage_not_visible": 0.20,
    "image_uncertain": 0.10,
    "vague_circumstances": 0.15,
    "late_declaration": 0.15,
    "new_policy": 0.15,
    "high_amount": 0.10,
}
VAGUE_WORDS = ["overnight", "alleged", "unknown", "nuit", "inconnu", "sans temoin", "no witness"]
HIGH_AMOUNT_EUR = 5000
LATE_DAYS = 30
NEW_POLICY_DAYS = 30

COVERAGE_FOR_TYPE = {"collision": "collision_damage", "theft": "theft", "glass": "glass"}

RISK_LEVELS = [(0.6, "high"), (0.3, "medium"), (0.0, "low")]
REVIEW_THRESHOLD = 0.5  # >= : revue fraude


def risk_level(score: float) -> str:
    return next(level for threshold, level in RISK_LEVELS if score >= threshold)


def _d(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value[:10]) if value else None
    except ValueError:
        return None


def payment_at_stake(store: EvidenceStore) -> bool:
    """Faux si la police ne contient aucune garantie pour ce type de sinistre."""
    types = store.find(field="incident_type")
    coverage = store.find(field="policy_coverage")
    if not types or not coverage:
        return True  # inconnu : on reste prudent
    needed = COVERAGE_FOR_TYPE.get(types[0].attributes["incident_type"])
    return needed is not None and needed in coverage[0].attributes["coverage"]


def score(store: EvidenceStore, issues: list[Issue], declared_at: str | None = None) -> Fraud:
    signals: list[FraudSignal] = []

    for issue in issues:
        code = issue.code
        if code == "outside_policy_period":
            continue  # probleme de couverture, pas indice de fraude
        if code == "amount_mismatch":
            amounts = [store.get(i).attributes["amount_eur"] for i in issue.evidence_ids]
            if max(amounts) >= 2 * min(amounts):
                code = "amount_mismatch_x2"
        signals.append(FraudSignal(code=code, weight=WEIGHTS[code], explanation=issue.message,
                                   evidence_ids=issue.evidence_ids))

    desc = store.find(field="description")
    if desc:
        text = desc[0].claim.lower()
        hits = [w for w in VAGUE_WORDS if w in text]
        if hits:
            signals.append(FraudSignal(
                code="vague_circumstances", weight=WEIGHTS["vague_circumstances"],
                explanation=f"Circonstances peu verifiables dans la description ({', '.join(hits)}).",
                evidence_ids=[desc[0].evidence_id]))

    amount = store.find(field="estimated_amount")
    if amount and amount[0].attributes["amount_eur"] > HIGH_AMOUNT_EUR:
        signals.append(FraudSignal(
            code="high_amount", weight=WEIGHTS["high_amount"],
            explanation=f"Montant declare eleve (> {HIGH_AMOUNT_EUR} EUR).",
            evidence_ids=[amount[0].evidence_id]))

    inc = store.find(field="incident_date")
    inc_date = _d(inc[0].attributes["incident_date"]) if inc else None
    declared = _d(declared_at)
    if inc_date and declared and (declared - inc_date).days > LATE_DAYS:
        signals.append(FraudSignal(
            code="late_declaration", weight=WEIGHTS["late_declaration"],
            explanation=f"Declaration {(declared - inc_date).days} jours apres le sinistre.",
            evidence_ids=[inc[0].evidence_id]))

    period = store.find(field="policy_period")
    start = _d(period[0].attributes["effective_from"]) if period else None
    if inc_date and start and 0 <= (inc_date - start).days < NEW_POLICY_DAYS:
        signals.append(FraudSignal(
            code="new_policy", weight=WEIGHTS["new_policy"],
            explanation=f"Sinistre {(inc_date - start).days} jours apres la souscription.",
            evidence_ids=[inc[0].evidence_id, period[0].evidence_id]))

    raw = 1.0
    for s in signals:
        raw *= 1 - s.weight
    raw = round(1 - raw, 3)

    final = raw if payment_at_stake(store) else 0.0
    texts = [f"{s.explanation} (poids {s.weight})" for s in signals]
    if not signals:
        texts = ["Aucun indice de fraude detecte."]
    elif final == 0.0:
        texts.append("Aucune garantie applicable : pas de paiement en jeu, risque ramene a 0.")
    return Fraud(score=final, signals=texts, details=signals)
