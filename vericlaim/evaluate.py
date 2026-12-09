"""Evaluation : compare les decisions aux resultats attendus et calcule les
metriques demandees par RESULTS_EXPECTATIONS.md.

Un dossier d'evaluation contient claims.json, expected-results.json et
(facultatif) policies.json. On l'utilise sur :
- data/synthetic-dataset  : les 4 cas de developpement (labels visibles) ;
- data/eval-holdout       : cas caches ecrits sans lire le code (jeu de test).
"""

from __future__ import annotations

import json
import statistics
import time
from collections import Counter
from pathlib import Path

from vericlaim.arbiter import invalid_citations
from vericlaim.contract import ClauseRetriever, load_clauses
from vericlaim.intake import load_claims, load_policies
from vericlaim.models import ErrorCode
from vericlaim.pipeline import process_claim

ROUTES = ["automatic", "human_review", "fraud_review"]
TIMING_REPEATS = 20


def _prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f1 = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"precision": _r(p), "recall": _r(r), "f1": _r(f1), "tp": tp, "fp": fp, "fn": fn}


def _r(x):
    return None if x is None else round(x, 3)


def evaluate_dir(dataset_dir: str | Path, contract_path: str | Path, out_dir: str | Path) -> dict:
    dataset_dir, out_dir = Path(dataset_dir), Path(out_dir)
    root_policies = Path(__file__).resolve().parents[1] / "data" / "synthetic-dataset" / "policies.json"
    policies = load_policies(root_policies)
    if (dataset_dir / "policies.json").exists():
        policies.update(load_policies(dataset_dir / "policies.json"))
    retriever = ClauseRetriever(load_clauses(contract_path))
    expected = {e["claim_id"]: e for e in json.loads((dataset_dir / "expected-results.json").read_text("utf-8"))}

    rows, latencies, stage_errors = [], [], Counter()
    for raw in load_claims(dataset_dir / "claims.json"):
        store, d = process_claim(raw, dataset_dir, policies, retriever)
        runs = []
        for _ in range(TIMING_REPEATS):
            t0 = time.perf_counter()
            process_claim(raw, dataset_dir, policies, retriever)
            runs.append((time.perf_counter() - t0) * 1000)
        latencies.append(statistics.median(runs))
        for e in d.errors:
            stage_errors[e.stage] += 1
        exp = expected.get(d.claim_id, {})
        bad_cites = invalid_citations(d, store) if store else []
        rows.append({
            "claim_id": d.claim_id,
            "expected_decision": exp.get("coverage_decision"), "decision": d.decision,
            "expected_route": exp.get("route"), "route": d.route,
            "expected_fraud_risk": exp.get("fraud_risk"), "fraud_risk": d.fraud_risk,
            "fraud_score": d.fraud_score,
            "required_citations": exp.get("required_citations", []),
            "missing_citations": sorted(set(exp.get("required_citations", [])) - set(d.citations)),
            "invalid_citations": bad_cites,
            "citation_rejected": any(e.code == ErrorCode.CITATION_INVALID for e in d.errors),
            "has_citation": bool(d.citations),
            "explanation": d.explanation,
        })

    labelled = [r for r in rows if r["expected_route"]]
    n = len(labelled)

    def acc(key):
        return _r(sum(r[key] == r[f"expected_{key}"] for r in labelled) / n) if n else None

    route_metrics = {}
    for route in ROUTES:
        tp = sum(r["route"] == route and r["expected_route"] == route for r in labelled)
        fp = sum(r["route"] == route and r["expected_route"] != route for r in labelled)
        fn = sum(r["route"] != route and r["expected_route"] == route for r in labelled)
        route_metrics[route] = _prf(tp, fp, fn)

    confusion = {exp: {pred: sum(r["expected_route"] == exp and r["route"] == pred for r in labelled)
                       for pred in ROUTES} for exp in ROUTES}

    # Fraude : positif = dossier attendu en revue fraude ; predit positif = route fraud_review.
    fraud_rows = [r for r in labelled if r["expected_fraud_risk"] != "unknown"]
    ftp = sum(r["route"] == "fraud_review" and r["expected_route"] == "fraud_review" for r in labelled)
    ffp = sum(r["route"] == "fraud_review" and r["expected_route"] != "fraud_review" for r in labelled)
    ffn = sum(r["route"] != "fraud_review" and r["expected_route"] == "fraud_review" for r in labelled)

    required = sum(len(r["required_citations"]) for r in labelled)
    lat_sorted = sorted(latencies)
    p95 = lat_sorted[min(len(lat_sorted) - 1, int(round(0.95 * (len(lat_sorted) - 1))))] if lat_sorted else None

    summary = {
        "dataset": str(dataset_dir.name),
        "n_claims": len(rows), "n_labelled": n,
        "decision_accuracy": acc("decision"),
        "route_accuracy": acc("route"),
        "decision_and_route_accuracy": _r(sum(r["decision"] == r["expected_decision"] and
                                              r["route"] == r["expected_route"] for r in labelled) / n) if n else None,
        "fraud_risk_accuracy": _r(sum(r["fraud_risk"] == r["expected_fraud_risk"] for r in fraud_rows)
                                  / len(fraud_rows)) if fraud_rows else None,
        "human_review_rate": _r(sum(r["route"] != "automatic" for r in rows) / len(rows)) if rows else None,
        "expected_human_review_rate": _r(sum(r["expected_route"] != "automatic" for r in labelled) / n) if n else None,
        "required_citation_recall": _r(sum(len(r["required_citations"]) - len(r["missing_citations"])
                                           for r in labelled) / required) if required else None,
        "invalid_citation_rate": _r(sum(bool(r["invalid_citations"]) for r in rows) / len(rows)) if rows else None,
        "decisions_without_citation": sum(not r["has_citation"] for r in rows),
        "routing": route_metrics,
        "route_confusion_matrix": confusion,
        "fraud_review_detection": _prf(ftp, ffp, ffn),
        "latency_ms": {"mean": _r(statistics.mean(latencies)) if latencies else None, "p95": _r(p95),
                       "repeats_per_claim": TIMING_REPEATS},
        "errors_by_stage": dict(stage_errors),
        "estimated_cost_eur_per_claim": 0.0,
        "cost_note": "Execution 100 % locale (aucun appel API payant). Cout = temps CPU negligeable.",
    }
    report = {"summary": summary, "cases": rows}

    out_dir.mkdir(parents=True, exist_ok=True)
    name = dataset_dir.name
    (out_dir / f"metrics-{name}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), "utf-8")
    (out_dir / f"metrics-{name}.md").write_text(to_markdown(report), "utf-8")
    return report


def to_markdown(report: dict) -> str:
    s = report["summary"]
    lines = [
        f"# Resultats - {s['dataset']} ({s['n_claims']} dossiers)", "",
        "| Metrique | Valeur |", "|---|---|",
        f"| Exactitude de la decision | {s['decision_accuracy']} |",
        f"| Exactitude du routage | {s['route_accuracy']} |",
        f"| Decision + routage exacts | {s['decision_and_route_accuracy']} |",
        f"| Exactitude du niveau de risque fraude | {s['fraud_risk_accuracy']} |",
        f"| Taux de revue humaine / fraude (predit / attendu) | {s['human_review_rate']} / {s['expected_human_review_rate']} |",
        f"| Rappel des clauses obligatoires | {s['required_citation_recall']} |",
        f"| Taux de citations invalides | {s['invalid_citation_rate']} |",
        f"| Decisions sans citation | {s['decisions_without_citation']} |",
        f"| Detection revue fraude (P / R / F1) | {s['fraud_review_detection']['precision']} / "
        f"{s['fraud_review_detection']['recall']} / {s['fraud_review_detection']['f1']} |",
        f"| Latence moyenne / p95 (ms) | {s['latency_ms']['mean']} / {s['latency_ms']['p95']} |",
        f"| Cout estime par dossier | {s['estimated_cost_eur_per_claim']} EUR |", "",
        "## Matrice de confusion du routage (lignes = attendu, colonnes = predit)", "",
        "| attendu \\ predit | " + " | ".join(ROUTES) + " |", "|---|" + "---|" * len(ROUTES),
        *(f"| {exp} | " + " | ".join(str(s['route_confusion_matrix'][exp][p]) for p in ROUTES) + " |"
          for exp in ROUTES),
        "", "## Detail par dossier", "",
        "| Dossier | Decision (attendu) | Route (attendu) | Fraude | Clauses manquantes | OK |",
        "|---|---|---|---|---|---|",
    ]
    for r in report["cases"]:
        ok = r["decision"] == r["expected_decision"] and r["route"] == r["expected_route"]
        lines.append(f"| {r['claim_id']} | {r['decision']} ({r['expected_decision']}) | {r['route']} "
                     f"({r['expected_route']}) | {r['fraud_score']:.2f} {r['fraud_risk']} | "
                     f"{', '.join(r['missing_citations']) or '-'} | {'oui' if ok else 'NON'} |")
    return "\n".join(lines) + "\n"
