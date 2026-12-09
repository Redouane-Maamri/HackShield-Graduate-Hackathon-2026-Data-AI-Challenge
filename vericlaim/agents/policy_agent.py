"""Agent police : traduit la police d'assurance du dossier en preuves `contract`.

Il ne juge pas la couverture : il expose les faits (garanties, periode,
franchise) pour que l'arbitre decide en ne lisant que l'EvidenceStore.
"""

from __future__ import annotations

from vericlaim.models import Evidence, Policy


def run(policy: Policy) -> list[Evidence]:
    ref = f"policies.json#{policy.policy_id}"
    ev = [
        Evidence(
            evidence_id="ev-policy-coverage", source_type="contract", source_ref=f"{ref}/coverage",
            claim=f"La police {policy.policy_id} couvre : {', '.join(policy.coverage) or 'aucune garantie listee'}.",
            confidence=1.0, attributes={"field": "policy_coverage", "coverage": policy.coverage},
        ),
        Evidence(
            evidence_id="ev-policy-deductible", source_type="contract", source_ref=f"{ref}/deductible_eur",
            claim=f"La franchise de la police est de {policy.deductible_eur:g} EUR.", confidence=1.0,
            attributes={"field": "policy_deductible", "deductible_eur": policy.deductible_eur},
        ),
    ]
    if policy.effective_from and policy.effective_to:
        ev.append(Evidence(
            evidence_id="ev-policy-period", source_type="contract", source_ref=f"{ref}/effective",
            claim=f"La police est valable du {policy.effective_from} au {policy.effective_to}.", confidence=1.0,
            attributes={"field": "policy_period", "effective_from": policy.effective_from,
                        "effective_to": policy.effective_to},
        ))
    return ev
