"""Agent formulaire : transforme les champs declares en preuves `form`.

Les declarations du client sont des affirmations, pas des faits verifies :
la confiance vaut 1.0 pour "le client a declare X", et le recoupement avec
les autres pieces est fait plus tard par l'auditeur de coherence.
"""

from __future__ import annotations

import re

from vericlaim.models import Claim, Evidence

# Inference prudente du type de sinistre quand le formulaire ne le donne pas.
TYPE_KEYWORDS = {
    "collision": ["choc", "collision", "impact", "accroch", "heurt", "parking", "stationnement"],
    "mechanical_failure": ["panne", "moteur", "engine", "failure", "breakdown"],
    "theft": ["vol", "theft", "stolen", "vole"],
    "glass": ["pare-brise", "vitre", "windshield", "glass", "bris de glace", "glace"],
}

# Types dont la garantie change tout : si la description en contredit un, le type declare n'est
# plus fiable (collision et bris de glace, voisins, ne sont pas une contradiction).
DECISIVE_TYPES = {"mechanical_failure", "theft"}


def type_conflict(declared: str | None, description: str | None) -> str | None:
    """Type decrit dans le recit s'il contredit le type declare, sinon None."""
    if not declared or not description:
        return None
    # "sans collision", "no collision", "without a collision" : une negation n'est pas un recit.
    text = NEGATION.sub(" ", description.lower())
    if _mentions(text, declared):  # le recit confirme le type declare
        return None
    described = infer_type(text)
    if described and described != declared and ({declared, described} & DECISIVE_TYPES):
        return described
    return None


NEGATION = re.compile(r"\b(?:sans|no|not|without|aucun|aucune|pas de)\s+(?:a\s+|an\s+|une?\s+)?\w+")


def _mentions(text: str, incident_type: str) -> bool:
    return any(re.search(rf"\b{re.escape(w)}", text) for w in TYPE_KEYWORDS.get(incident_type, []))

ZONE_KEYWORDS = {
    "front": ["avant", "front", "pare-chocs avant", "bumper"],
    "rear": ["arriere", "rear", "back"],
    "left": ["gauche", "left"],
    "right": ["droit", "droite", "right"],
    "side": ["lateral", "laterale", "lateral", "side", "portiere", "door", "aile"],
}


def detect_zones(text: str) -> list[str]:
    low = text.lower()
    return sorted(z for z, words in ZONE_KEYWORDS.items() if any(w in low for w in words))


def infer_type(description: str) -> str | None:
    low = description.lower()
    for incident_type, words in TYPE_KEYWORDS.items():
        if any(re.search(rf"\b{re.escape(w)}", low) for w in words):
            return incident_type
    return None


def run(claim: Claim) -> list[Evidence]:
    ev: list[Evidence] = []
    inc = claim.incident
    ref = f"{claim.claim_id}#/incident"

    if inc.date:
        ev.append(Evidence(
            evidence_id="ev-form-incident-date", source_type="form", source_ref=f"{ref}/date",
            claim=f"La date du sinistre declaree est le {inc.date}.", confidence=1.0,
            attributes={"field": "incident_date", "incident_date": inc.date},
        ))

    incident_type, type_conf = inc.type, 1.0
    if not incident_type and inc.description:
        incident_type, type_conf = infer_type(inc.description), 0.7
    described = type_conflict(inc.type, inc.description)
    if incident_type:
        origin = "declare" if type_conf == 1.0 else "deduit de la description"
        attributes = {"field": "incident_type", "incident_type": incident_type}
        text = f"Type de sinistre {origin} : {incident_type}."
        if described:  # le recit dit autre chose : on ne decide pas sur ce type
            type_conf = 0.5
            attributes.update(declared_type=incident_type, described_type=described)
            text += f" La description evoque plutot : {described}."
        ev.append(Evidence(
            evidence_id="ev-form-incident-type", source_type="form", source_ref=f"{ref}/type",
            claim=text, confidence=type_conf, attributes=attributes,
        ))

    if inc.description:
        ev.append(Evidence(
            evidence_id="ev-form-description", source_type="form", source_ref=f"{ref}/description",
            claim=f"Description declaree : \"{inc.description}\"", confidence=1.0,
            attributes={"field": "description", "zones": detect_zones(inc.description)},
        ))

    if claim.estimated_amount_eur is not None:
        ev.append(Evidence(
            evidence_id="ev-form-estimated-amount", source_type="form",
            source_ref=f"{claim.claim_id}#/estimated_amount_eur",
            claim=f"Montant estime declare : {claim.estimated_amount_eur:g} EUR.", confidence=1.0,
            attributes={"field": "estimated_amount", "amount_eur": claim.estimated_amount_eur},
        ))
    return ev
