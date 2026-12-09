"""Projet de lettre au client, genere a partir de la Decision (sans LLM).

La lettre est un brouillon pour le gestionnaire : elle reprend uniquement ce
que la decision contient (montant, clauses citees, motif) et n'accuse jamais
le client. Pour une revue fraude, le client est simplement informe d'une
verification complementaire.
"""

from __future__ import annotations

from vericlaim.models import Decision

CLOSING = "Nous restons a votre disposition pour toute question.\n\nCordialement,\nLe service sinistres"


def draft_letter(decision: Decision) -> str:
    clauses = ", ".join(c for c in decision.citations if c.startswith("C-")) or "-"
    head = f"Objet : votre declaration de sinistre {decision.claim_id}\n\nMadame, Monsieur,\n\n"

    if decision.decision == "covered" and not decision.needs_human_review:
        body = (f"Nous avons le plaisir de vous informer que votre sinistre est pris en charge.\n"
                f"Montant de l'indemnisation : {decision.eligible_amount_eur:g} EUR, apres deduction de la "
                f"franchise prevue a votre contrat.\n"
                f"References contractuelles : {clauses}.\n\n")
    elif decision.decision == "not_covered":
        body = (f"Apres examen de votre dossier, nous ne sommes pas en mesure de prendre ce sinistre en charge.\n"
                f"Motif : {decision.explanation.removeprefix('Non couvert : ')}\n"
                f"References contractuelles : {clauses}.\n"
                f"Si vous disposez d'elements complementaires, vous pouvez nous les transmettre.\n\n")
    elif decision.route == "fraud_review":
        body = ("Votre dossier fait l'objet d'une verification complementaire par un gestionnaire, "
                "comme le prevoit votre contrat lorsque certaines informations doivent etre confirmees.\n"
                "Il ne s'agit pas d'une decision definitive. Un conseiller pourra vous contacter pour "
                "completer votre dossier.\n\n")
    else:
        missing = decision.explanation.removeprefix("Revue humaine : ").split(". ")[0]
        body = (f"Votre dossier est en cours d'examen par un gestionnaire.\n"
                f"Pour poursuivre son traitement, merci de verifier les elements suivants : {missing}.\n\n")
    return head + body + CLOSING
