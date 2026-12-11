"""Qualite des etapes intermediaires (RESULTS_EXPECTATIONS.md, "Extraction et preuves" et "Exploitation").

Trois mesures, calculees a partir des EvidenceStores et des decisions deja produites :

1. `extraction_accuracy` : les agents ont-ils lu la bonne valeur dans chaque piece ?
   Comparaison champ par champ avec `extraction-labels.json`, releve a la main.
2. `agent_health` : combien de fois chaque agent a tourne, reussi, signale un probleme
   ou plante ; erreurs de schema ; decisions rejetees par le controle des citations.
3. `citation_support` : une citation qui EXISTE ne suffit pas, elle doit SOUTENIR la
   conclusion. Ce verificateur est independant de l'arbitre : il refait le raisonnement
   a partir des seules preuves citees (ex. devis cite - franchise citee = montant accorde)
   et verifie que chaque preuve citee est pertinente pour la regle appliquee.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from vericlaim.fraud import COVERAGE_FOR_TYPE
from vericlaim.models import Decision, ErrorCode, EvidenceStore

DOCUMENT_FIELDS = ["amount_eur", "estimate_date", "zones"]
IMAGE_FIELDS = ["damage_visible", "zones"]

# Regle de l'arbitre -> champs de preuves pertinents et clauses attendues.
RULE_FIELDS = {
    1: {"incident_type", "policy_coverage"},
    2: {"incident_date", "policy_period"},
    3: {"description", "incident_date", "incident_type"},
    6: {"incident_date", "estimate_amount", "policy_coverage", "policy_deductible", "policy_period",
        "image_damage"},
    "6-sans-montant": {"description", "incident_date", "incident_type", "policy_coverage"},
}
RULE_CLAUSES = {2: {"C-01"}, 3: {"C-03"}, 4: {"C-01", "C-04"}, 5: {"C-01"}, 6: {"C-01", "C-05"},
                "6-sans-montant": {"C-03"}}


def _r(x):
    return None if x is None else round(x, 3)


def load_labels(dataset_dir: Path) -> dict | None:
    path = Path(dataset_dir) / "extraction-labels.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else None


# --------------------------------------------------------------------------- 1. extraction

def _document_values(store: EvidenceStore, ref: str) -> dict:
    out = {}
    for e in store.evidences:
        if e.source_type != "pdf" or e.attributes.get("document") != ref:
            continue
        field = e.attributes.get("field")
        if field == "estimate_amount":
            out["amount_eur"] = e.attributes.get("amount_eur")
        elif field == "estimate_date":
            out["estimate_date"] = e.attributes.get("estimate_date")
        elif field == "estimate_zone":
            out["zones"] = sorted(e.attributes.get("zones") or [])
    return out


def _image_values(store: EvidenceStore, ref: str) -> dict:
    for e in store.evidences:
        if e.source_type == "image" and e.attributes.get("field") == "image_damage" \
                and e.attributes.get("document") == ref:
            return {"damage_visible": e.attributes.get("damage_visible"),
                    "zones": sorted(e.attributes.get("zones") or [])}
    return {}


def _same(field: str, got, want) -> bool:
    if field == "zones":
        return got is not None and sorted(got) == sorted(want)
    if field == "amount_eur":
        return got is not None and abs(float(got) - float(want)) < 0.005
    return got == want


def extraction_accuracy(stores: dict[str, EvidenceStore], labels: dict | None) -> dict | None:
    """Exactitude champ par champ, chaque piece comptee une fois (premier dossier qui la contient)."""
    if not labels:
        return None
    seen: dict[str, tuple[str, EvidenceStore]] = {}
    for cid, store in stores.items():
        refs = {e.attributes.get("document") for e in store.evidences if e.attributes.get("document")}
        refs |= {e.source_ref for e in store.errors if e.source_ref}
        for ref in refs:
            seen.setdefault(ref, (cid, store))

    fields: dict[str, Counter] = defaultdict(Counter)
    mismatches, refusals = [], {"expected": 0, "correct": 0, "cases": []}
    for kind, items, getter, names in [("document", labels.get("documents", {}), _document_values, DOCUMENT_FIELDS),
                                       ("image", labels.get("images", {}), _image_values, IMAGE_FIELDS)]:
        for ref, truth in items.items():
            if ref not in seen:
                continue
            cid, store = seen[ref]
            got = getter(store, ref)
            if truth.get("readable") is False:
                refusals["expected"] += 1
                flagged = any(e.source_ref == ref for e in store.errors)
                ok = not got and flagged
                refusals["correct"] += ok
                refusals["cases"].append({"piece": ref, "claim_id": cid, "no_value_extracted": not got,
                                          "error_visible": flagged, "ok": ok})
                continue
            for name in names:
                want = truth.get(name)
                if want is None:
                    continue
                key = f"{kind}.{name}"
                fields[key]["n"] += 1
                if _same(name, got.get(name), want):
                    fields[key]["correct"] += 1
                else:
                    mismatches.append({"piece": ref, "claim_id": cid, "field": key,
                                       "expected": want, "extracted": got.get(name)})

    per_field = {k: {"n": c["n"], "correct": c["correct"], "accuracy": _r(c["correct"] / c["n"])}
                 for k, c in sorted(fields.items())}
    n = sum(c["n"] for c in fields.values())
    correct = sum(c["correct"] for c in fields.values())
    labelled = set(labels.get("documents", {})) | set(labels.get("images", {}))
    return {"pieces_checked": len(labelled & set(seen)),
            "fields_checked": n, "fields_correct": correct, "overall_accuracy": _r(correct / n) if n else None,
            "per_field": per_field, "mismatches": mismatches,
            "unreadable_refused": {**refusals, "rate": _r(refusals["correct"] / refusals["expected"])
                                   if refusals["expected"] else None}}


# --------------------------------------------------------------------------- 2. agents

def agent_health(decisions: list[Decision]) -> dict:
    runs: dict[str, Counter] = defaultdict(Counter)
    for d in decisions:
        for t in d.trace:
            runs[t.stage]["runs"] += 1
            runs[t.stage][t.status] += 1
    per_agent = {}
    for stage, c in sorted(runs.items()):
        per_agent[stage] = {"runs": c["runs"], "ok": c["ok"], "warning": c["warning"], "crash": c["error"],
                            "crash_rate": _r(c["error"] / c["runs"]),
                            "problem_rate": _r((c["error"] + c["warning"]) / c["runs"])}
    errors = [e for d in decisions for e in d.errors]
    return {
        "per_agent": per_agent,
        "schema_errors": sum(e.stage == "schema" for e in errors),
        "citation_rejections": sum(e.code == ErrorCode.CITATION_INVALID for e in errors),
        "regenerated_outputs": 0,
        "regeneration_note": "Chaine deterministe : une sortie invalide est rejetee et envoyee en revue, "
                             "jamais regeneree.",
    }


# --------------------------------------------------------------------------- 3. citations

def _rule(decision: Decision) -> int | str | None:
    fired = [s.rule for s in decision.rule_path if s.triggered]
    if not fired:
        return None
    # Regle 6 declenchee sans montant etabli par une piece : revue humaine (C-03), pas un accord.
    if fired[-1] == 6 and decision.decision != "covered":
        return "6-sans-montant"
    return fired[-1]


def type_conflict_cited(cited_ev) -> bool:
    """Regle 5 declenchee par un type declare que la description contredit."""
    return any(e.attributes.get("field") == "incident_type" and e.attributes.get("described_type") for e in cited_ev)


def check_support(decision: Decision, store: EvidenceStore) -> dict:
    """Refait le raisonnement a partir des seules preuves citees.

    Retourne {"rule", "supported", "citations": {id: pertinent?}, "problems": [...]}.
    """
    rule = _rule(decision)
    cited_ev = [store.get(c) for c in decision.citations if c.startswith("ev-")]
    cited_ev = [e for e in cited_ev if e is not None]
    clauses = {c for c in decision.citations if c.startswith("C-")}
    problems: list[str] = []
    if rule is None or rule == 0:
        return {"rule": rule, "supported": None, "citations": {}, "problems": ["dossier invalide, pas de regle"]}

    by_field = {}
    for e in cited_ev:
        by_field.setdefault(e.attributes.get("field"), e)

    signal_ids = {i for s in store.fraud.details for i in s.evidence_ids}
    pertinent = {}
    for e in cited_ev:
        if "clause_id" in e.attributes:  # preuve "clause du contrat" (la police est aussi source_type=contract)
            ok = e.attributes["clause_id"] in clauses
        elif rule == 5 and type_conflict_cited(cited_ev):
            ok = e.attributes.get("field") in ("incident_type", "description")
        elif rule in (4, 5):
            ok = e.evidence_id in signal_ids
        else:
            ok = e.attributes.get("field") in RULE_FIELDS.get(rule, set())
        pertinent[e.evidence_id] = ok
        if not ok:
            problems.append(f"{e.evidence_id} ne porte pas sur la regle {rule}")

    needed = set(RULE_CLAUSES.get(rule, set()))
    if rule == 1 and by_field.get("incident_type") and \
            by_field["incident_type"].attributes.get("incident_type") == "mechanical_failure":
        needed.add("C-02")
    for c in sorted(needed - clauses):
        problems.append(f"clause {c} attendue pour la regle {rule} mais non citee")

    # Le fait decisif doit se deduire des preuves citees.
    if rule == 1:
        t, cov = by_field.get("incident_type"), by_field.get("policy_coverage")
        if not (t and cov):
            problems.append("type de sinistre ou garanties non cites")
        elif COVERAGE_FOR_TYPE.get(t.attributes["incident_type"]) in cov.attributes.get("coverage", []):
            problems.append("les preuves citees montrent une garantie applicable")
    elif rule == 2:
        d, p = by_field.get("incident_date"), by_field.get("policy_period")
        if not (d and p):
            problems.append("date ou periode non citee")
        elif p.attributes["effective_from"] <= d.attributes["incident_date"] <= p.attributes["effective_to"]:
            problems.append("la date citee est dans la periode citee")
    elif rule == 5 and type_conflict_cited(cited_ev):
        t = by_field.get("incident_type")
        if t.attributes.get("described_type") == t.attributes.get("incident_type"):
            problems.append("le type cite ne contredit pas la description")
    elif rule in (4, 5):
        if not any("clause_id" not in e.attributes for e in cited_ev):
            problems.append("aucune preuve de signal citee")
    elif rule == "6-sans-montant":
        if any(e.attributes.get("field") == "estimate_amount" for e in store.evidences):
            problems.append("un montant est etabli par une piece : la regle 'sans montant' ne s'applique pas")
    elif rule == 6:
        est, ded = by_field.get("estimate_amount"), by_field.get("policy_deductible")
        d, p = by_field.get("incident_date"), by_field.get("policy_period")
        if not est:
            problems.append("montant du devis non cite")
        else:
            expected = max(0.0, est.attributes["amount_eur"] - (ded.attributes["deductible_eur"] if ded else 0))
            if decision.eligible_amount_eur is None or abs(expected - decision.eligible_amount_eur) > 0.005:
                problems.append(f"devis cite - franchise citee = {expected:g}, montant accorde "
                                f"{decision.eligible_amount_eur}")
        if d and p and not (p.attributes["effective_from"] <= d.attributes["incident_date"]
                            <= p.attributes["effective_to"]):
            problems.append("la date citee est hors de la periode citee")

    return {"rule": rule, "supported": not problems, "citations": pertinent, "problems": problems}


def citation_support(pairs: list[tuple[Decision, EvidenceStore]]) -> dict:
    checks = [(d, check_support(d, s)) for d, s in pairs if s is not None]
    judged = [(d, c) for d, c in checks if c["supported"] is not None]
    cites = [ok for _, c in judged for ok in c["citations"].values()]
    return {
        "decisions_checked": len(judged),
        "decisions_fully_supported": sum(c["supported"] for _, c in judged),
        "supported_decision_rate": _r(sum(c["supported"] for _, c in judged) / len(judged)) if judged else None,
        "evidence_citations_checked": len(cites),
        "pertinent_citation_rate": _r(sum(cites) / len(cites)) if cites else None,
        "unsupported": [{"claim_id": d.claim_id, "rule": c["rule"], "problems": c["problems"]}
                        for d, c in judged if not c["supported"]],
    }
