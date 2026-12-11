"""Auditeur de coherence : recoupe les preuves entre elles (formulaire, devis,
images, police) et liste les pieces manquantes. Il lit uniquement l'EvidenceStore.

Deux sorties :
- `missing` : pieces requises absentes (-> revue humaine, clause C-03) ;
- `issues`  : contradictions, chacune avec une gravite et les preuves en cause.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from vericlaim.models import Consistency, EvidenceStore

# Pieces exigees selon le type de sinistre (C-03 : description + preuve raisonnable du dommage).
REQUIRED = {
    "collision": ["description", "repair_estimate", "damage_image"],
    "glass": ["description", "repair_estimate"],
    "theft": ["description"],
    "mechanical_failure": ["description"],
}
AMOUNT_TOLERANCE = 0.25  # ecart relatif tolere entre montant declare et devis


@dataclass
class Issue:
    code: str
    severity: str  # "strong" = contradiction materielle, "weak" = a verifier
    message: str
    evidence_ids: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        return f"[{self.code}] {self.message} ({', '.join(self.evidence_ids)})"


def _d(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _first(store: EvidenceStore, field_name: str):
    found = store.find(field=field_name)
    return found[0] if found else None


def missing_evidence(store: EvidenceStore) -> list[str]:
    type_ev = _first(store, "incident_type")
    incident_type = type_ev.attributes["incident_type"] if type_ev else None
    have = {
        "description": _first(store, "description") is not None,
        "repair_estimate": _first(store, "estimate_amount") is not None,
        "damage_image": bool(store.find(field="image_damage")),
    }
    missing = [] if incident_type else ["incident_type"]
    missing += [p for p in REQUIRED.get(incident_type or "", ["description"]) if not have[p]]
    return missing


def audit(store: EvidenceStore) -> tuple[Consistency, list[Issue], list[str]]:
    issues: list[Issue] = []
    inc_date_ev = _first(store, "incident_date")
    inc_date = _d(inc_date_ev.attributes["incident_date"]) if inc_date_ev else None

    # 1. Devis date d'avant le sinistre declare : impossible pour un vrai sinistre.
    for est in store.find(field="estimate_date"):
        est_date = _d(est.attributes["estimate_date"])
        if inc_date and est_date and est_date < inc_date:
            issues.append(Issue(
                "estimate_before_incident", "strong",
                f"Le devis ({est_date}) est anterieur a la date du sinistre declaree ({inc_date}).",
                [est.evidence_id, inc_date_ev.evidence_id]))

    # 2. Montant declare tres different du devis.
    declared = _first(store, "estimated_amount")
    for est in store.find(field="estimate_amount"):
        if declared:
            a, b = declared.attributes["amount_eur"], est.attributes["amount_eur"]
            gap = abs(a - b) / max(a, b) if max(a, b) else 0
            if gap > AMOUNT_TOLERANCE:
                issues.append(Issue(
                    "amount_mismatch", "strong",
                    f"Montant declare {a:g} EUR contre {b:g} EUR au devis (ecart {gap:.0%}).",
                    [declared.evidence_id, est.evidence_id]))

    # 3. Zones : la zone declaree doit etre compatible avec le devis et les images.
    desc = _first(store, "description")
    declared_zones = set(desc.attributes.get("zones", [])) if desc else set()
    for est in store.find(field="estimate_zone"):
        est_zones = set(est.attributes.get("zones", []))
        if declared_zones and est_zones and not declared_zones & est_zones:
            issues.append(Issue(
                "zone_mismatch", "weak",
                f"Zone declaree {sorted(declared_zones)} differente de la zone du devis {sorted(est_zones)}.",
                [desc.evidence_id, est.evidence_id]))

    # Le classifieur VehiDE n'a jamais vu de vehicule intact : son "pas de dommage" veut dire "incertain"
    # (deja signale en low_quality), ce n'est pas un indice contre l'assure.
    images = [i for i in store.find(field="image_damage")
              if i.attributes.get("engine") != "vehide-onnx-classifier" or i.attributes.get("damage_visible")]
    if desc and images and not any(i.attributes.get("damage_visible") for i in images):
        issues.append(Issue(
            "damage_not_visible", "weak", "Aucune image ne montre le dommage declare.",
            [desc.evidence_id] + [i.evidence_id for i in images]))
    # 3b. La zone endommagee vue sur la photo doit recouper la zone declaree.
    #     Contradiction materielle (C-04) si la lecture de l'image est fiable.
    for img in images:
        img_zones = set(img.attributes.get("zones", []))
        if img.attributes.get("damage_visible") and declared_zones and img_zones and not declared_zones & img_zones:
            issues.append(Issue(
                "image_zone_mismatch", "strong" if img.confidence >= 0.75 else "weak",
                f"La photo montre un dommage {sorted(img_zones)}, la declaration parle de {sorted(declared_zones)}.",
                [desc.evidence_id, img.evidence_id]))

    # 3c. Photo deja presentee dans un dossier anterieur (historique) / prise avant le sinistre (EXIF).
    for reused in store.find(field="image_reused"):
        issues.append(Issue(
            "photo_reused", "strong", reused.claim,
            [reused.evidence_id, reused.attributes["image_evidence"]]))
    for img in store.find(field="image_damage") + store.find(field="image_checks"):
        shot = _d(img.attributes.get("exif_date"))
        if shot and inc_date and shot < inc_date:
            issues.append(Issue(
                "photo_before_incident", "strong",
                f"La photo a ete prise le {shot} (EXIF), avant le sinistre declare ({inc_date}).",
                [img.evidence_id, inc_date_ev.evidence_id]))

    for img in images:
        if img.confidence < 0.6:
            issues.append(Issue(
                "image_uncertain", "weak",
                "Lecture de l'image incertaine (indices visuels et description divergents).",
                [img.evidence_id]))

    # 4. Sinistre hors periode de validite (question de couverture, pas de fraude).
    period = _first(store, "policy_period")
    if period and inc_date:
        start, end = _d(period.attributes["effective_from"]), _d(period.attributes["effective_to"])
        if start and end and not start <= inc_date <= end:
            issues.append(Issue(
                "outside_policy_period", "strong",
                f"Sinistre du {inc_date} hors periode de validite ({start} - {end}).",
                [inc_date_ev.evidence_id, period.evidence_id]))

    missing = missing_evidence(store)
    fraud_relevant = [i for i in issues if i.code != "outside_policy_period"]
    if any(i.severity == "strong" for i in fraud_relevant):
        status = "inconsistent"
    elif fraud_relevant or missing:
        status = "ambiguous"
    else:
        status = "consistent"
    return Consistency(status=status, issues=[str(i) for i in issues]), issues, missing
