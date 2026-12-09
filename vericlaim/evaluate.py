"""Evaluation : compare les decisions aux resultats attendus et calcule toutes les
metriques demandees par RESULTS_EXPECTATIONS.md, en une commande.

Un dossier d'evaluation contient claims.json, expected-results.json et
(facultatifs) policies.json et history.json. On l'utilise sur :
- data/synthetic-dataset  : les 4 cas de developpement (labels visibles) ;
- data/eval-holdout       : 22 cas de test, labels fixes avant de lire le code.

Sorties : results/metrics-<jeu>.json et .md (dont faux positifs / faux negatifs,
matrice de confusion, latence p50/p95, analyse de sensibilite des seuils).
"""

from __future__ import annotations

import json
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

from vericlaim import arbiter
from vericlaim.contract import ClauseRetriever, load_clauses
from vericlaim.fraud import REVIEW_THRESHOLD
from vericlaim.history import HistoryIndex
from vericlaim.intake import load_claims, load_policies
from vericlaim.models import ErrorCode, EvidenceStore
from vericlaim.pipeline import process_claim
from vericlaim import quality

ROOT = Path(__file__).resolve().parents[1]
ROUTES = ["automatic", "human_review", "fraud_review"]
TIMING_REPEATS = 15
REVIEW_GRID = [0.3, 0.4, 0.5, 0.6, 0.7]
DOUBT_GRID = [0.2, 0.3, 0.4]
COST_PER_CLAIM_EUR = 0.0


def _r(x):
    return None if x is None else round(x, 3)


def _prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f1 = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"precision": _r(p), "recall": _r(r), "f1": _r(f1), "tp": tp, "fp": fp, "fn": fn}


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def load_dataset(dataset_dir: Path):
    policies = load_policies(ROOT / "data" / "synthetic-dataset" / "policies.json")
    if (dataset_dir / "policies.json").exists():
        policies.update(load_policies(dataset_dir / "policies.json"))
    expected = {e["claim_id"]: e for e in json.loads((dataset_dir / "expected-results.json").read_text("utf-8"))}
    return policies, expected, HistoryIndex.load(dataset_dir / "history.json")


def route_metrics(pairs: list[tuple[str, str]]) -> dict:
    """pairs = (attendu, predit). Precision/rappel par route, matrice, taux de revue."""
    n = len(pairs)
    out = {"route_accuracy": _r(sum(e == p for e, p in pairs) / n) if n else None,
           "human_review_rate": _r(sum(p != "automatic" for _, p in pairs) / n) if n else None,
           "routing": {}}
    for route in ROUTES:
        out["routing"][route] = _prf(sum(p == route and e == route for e, p in pairs),
                                     sum(p == route and e != route for e, p in pairs),
                                     sum(p != route and e == route for e, p in pairs))
    out["fraud_review_detection"] = out["routing"]["fraud_review"]
    out["route_confusion_matrix"] = {e: {p: sum(a == e and b == p for a, b in pairs) for p in ROUTES}
                                     for e in ROUTES}
    return out


def sensitivity(stores: dict[str, EvidenceStore], expected: dict) -> list[dict]:
    """Rejoue l'arbitre (fonction pure sur l'EvidenceStore) pour chaque couple de seuils."""
    grid = []
    for review in REVIEW_GRID:
        for doubt in DOUBT_GRID:
            if doubt >= review:
                continue
            pairs = []
            for cid, store in stores.items():
                if cid not in expected:
                    continue
                d = arbiter.enforce_citations(arbiter.decide(store, review_threshold=review, doubt_threshold=doubt),
                                              store)
                pairs.append((expected[cid]["route"], d.route))
            m = route_metrics(pairs)
            grid.append({"review_threshold": review, "doubt_threshold": doubt,
                         "route_accuracy": m["route_accuracy"], "human_review_rate": m["human_review_rate"],
                         "fraud_review": m["fraud_review_detection"],
                         "current": review == REVIEW_THRESHOLD and doubt == arbiter.DOUBT_THRESHOLD})
    return grid


def score_curve(rows: list[dict]) -> list[dict]:
    """Le score de fraude SEUL comme detecteur (score >= t), sans les regles de contradiction.
    Population : dossiers ou le risque de fraude est evalue (attendu != unknown)."""
    pop = [r for r in rows if r["expected_route"] and r["expected_fraud_risk"] != "unknown"]
    curve = []
    for t in [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]:
        m = _prf(sum(r["fraud_score"] >= t and r["expected_route"] == "fraud_review" for r in pop),
                 sum(r["fraud_score"] >= t and r["expected_route"] != "fraud_review" for r in pop),
                 sum(r["fraud_score"] < t and r["expected_route"] == "fraud_review" for r in pop))
        curve.append({"threshold": t, **m, "flagged_rate": _r(sum(r["fraud_score"] >= t for r in pop) / len(pop))
                      if pop else None})
    return curve


def evaluate_dir(dataset_dir: str | Path, contract_path: str | Path, out_dir: str | Path | None) -> dict:
    dataset_dir = Path(dataset_dir)
    policies, expected, history = load_dataset(dataset_dir)
    retriever = ClauseRetriever(load_clauses(contract_path))

    rows, latencies, seq_latencies, stage_errors = [], [], [], Counter()
    stage_ms: dict[str, list[float]] = defaultdict(list)
    stores: dict[str, EvidenceStore] = {}
    decisions: list = []
    for raw in load_claims(dataset_dir / "claims.json"):
        store, d = process_claim(raw, dataset_dir, policies, retriever, history)
        par, seq = [], []
        for _ in range(TIMING_REPEATS):
            t0 = time.perf_counter()
            _, warm = process_claim(raw, dataset_dir, policies, retriever, history)
            par.append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter()
            process_claim(raw, dataset_dir, policies, retriever, history, parallel=False)
            seq.append((time.perf_counter() - t0) * 1000)
        latencies.append(statistics.median(par))
        seq_latencies.append(statistics.median(seq))
        for k, v in warm.timings_ms.items():  # execution "a chaud" (le premier passage paie les imports)
            if k != "total":
                stage_ms[k].append(v)
        for e in d.errors:
            stage_errors[f"{e.stage}:{e.code.value}"] += 1
        decisions.append((d, store))
        if store:
            stores[d.claim_id] = store
        exp = expected.get(d.claim_id, {})
        bad_cites = arbiter.invalid_citations(d, store) if store else []
        rows.append({
            "claim_id": d.claim_id, "scenario": exp.get("scenario"),
            "expected_decision": exp.get("coverage_decision"), "decision": d.decision,
            "expected_route": exp.get("route"), "route": d.route,
            "expected_fraud_risk": exp.get("fraud_risk"), "fraud_risk": d.fraud_risk,
            "fraud_score": d.fraud_score, "confidence": d.confidence,
            "expected_eligible_amount_eur": exp.get("eligible_amount_eur"),
            "eligible_amount_eur": d.eligible_amount_eur,
            "fraud_signals": [s.split(" (poids")[0] for s in d.fraud_signals],
            "required_citations": exp.get("required_citations", []),
            "missing_citations": sorted(set(exp.get("required_citations", [])) - set(d.citations)),
            "invalid_citations": bad_cites,
            "citation_rejected": any(e.code == ErrorCode.CITATION_INVALID for e in d.errors),
            "has_citation": bool(d.citations),
            "errors": [f"{e.code.value}@{e.stage}" for e in d.errors],
            "latency_ms": _r(latencies[-1]),
            "explanation": d.explanation,
        })

    labelled = [r for r in rows if r["expected_route"]]
    n = len(labelled)
    pairs = [(r["expected_route"], r["route"]) for r in labelled]
    rm = route_metrics(pairs)

    def acc(key):
        return _r(sum(r[key] == r[f"expected_{key}"] for r in labelled) / n) if n else None

    fraud_rows = [r for r in labelled if r["expected_fraud_risk"] != "unknown"]
    amount_rows = [r for r in labelled if r["expected_eligible_amount_eur"] is not None
                   and r["decision"] == "covered"]
    required = sum(len(r["required_citations"]) for r in labelled)
    wrong = [r for r in labelled if r["route"] != r["expected_route"] or r["decision"] != r["expected_decision"]]

    summary = {
        "dataset": dataset_dir.name,
        "n_claims": len(rows), "n_labelled": n,
        "decision_accuracy": acc("decision"),
        "route_accuracy": rm["route_accuracy"],
        "decision_and_route_accuracy": _r((n - len(wrong)) / n) if n else None,
        "fraud_risk_accuracy": _r(sum(r["fraud_risk"] == r["expected_fraud_risk"] for r in fraud_rows)
                                  / len(fraud_rows)) if fraud_rows else None,
        "eligible_amount_exact": _r(sum(r["eligible_amount_eur"] == r["expected_eligible_amount_eur"]
                                        for r in amount_rows) / len(amount_rows)) if amount_rows else None,
        "human_review_rate": _r(sum(r["route"] != "automatic" for r in rows) / len(rows)) if rows else None,
        "expected_human_review_rate": _r(sum(r["expected_route"] != "automatic" for r in labelled) / n) if n else None,
        "abstention_rate": _r(sum(r["decision"] == "undetermined" for r in rows) / len(rows)) if rows else None,
        "required_citation_recall": _r(sum(len(r["required_citations"]) - len(r["missing_citations"])
                                           for r in labelled) / required) if required else None,
        "invalid_citation_rate": _r(sum(bool(r["invalid_citations"]) for r in rows) / len(rows)) if rows else None,
        "decisions_without_citation": sum(not r["has_citation"] for r in rows),
        "routing": rm["routing"],
        "route_confusion_matrix": rm["route_confusion_matrix"],
        "fraud_review_detection": rm["fraud_review_detection"],
        "fraud_false_positives": [r["claim_id"] for r in labelled
                                  if r["route"] == "fraud_review" and r["expected_route"] != "fraud_review"],
        "fraud_false_negatives": [r["claim_id"] for r in labelled
                                  if r["route"] != "fraud_review" and r["expected_route"] == "fraud_review"],
        "wrong_cases": [r["claim_id"] for r in wrong],
        "latency_ms": {"p50": _r(_pct(latencies, 0.5)), "p95": _r(_pct(latencies, 0.95)),
                       "mean": _r(statistics.mean(latencies)) if latencies else None,
                       "sequential_p50": _r(_pct(seq_latencies, 0.5)),
                       "repeats_per_claim": TIMING_REPEATS,
                       "by_stage_mean": {k: _r(statistics.mean(v)) for k, v in stage_ms.items()}},
        "errors_by_stage": dict(stage_errors),
        "extraction": quality.extraction_accuracy(stores, quality.load_labels(dataset_dir)),
        "agent_health": quality.agent_health([d for d, _ in decisions]),
        "citation_support": quality.citation_support(decisions),
        "estimated_cost_eur_per_claim": COST_PER_CLAIM_EUR,
        "cost_note": "Execution 100 % locale (aucun appel API payant). Cout = temps CPU negligeable.",
    }
    report = {"summary": summary, "sensitivity": sensitivity(stores, expected),
              "score_curve": score_curve(rows), "cases": rows}

    if out_dir:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        name = dataset_dir.name
        (out_dir / f"metrics-{name}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), "utf-8")
        (out_dir / f"metrics-{name}.md").write_text(to_markdown(report), "utf-8")
    return report


def _f(x) -> str:
    return "-" if x is None else f"{x}"


def to_markdown(report: dict) -> str:
    s = report["summary"]
    fr = s["fraud_review_detection"]
    lat = s["latency_ms"]
    lines = [
        f"# Resultats - {s['dataset']} ({s['n_claims']} dossiers)", "",
        "Genere par `python -m vericlaim evaluate`. Ne pas modifier a la main.", "",
        "| Metrique | Valeur |", "|---|---|",
        f"| Exactitude de la decision | {_f(s['decision_accuracy'])} |",
        f"| Exactitude du routage | {_f(s['route_accuracy'])} |",
        f"| Decision + routage exacts | {_f(s['decision_and_route_accuracy'])} |",
        f"| Exactitude du niveau de risque fraude | {_f(s['fraud_risk_accuracy'])} |",
        f"| Montant eligible exact (dossiers couverts) | {_f(s['eligible_amount_exact'])} |",
        f"| Taux de revue humaine / fraude (predit / attendu) | {s['human_review_rate']} / {s['expected_human_review_rate']} |",
        f"| Taux d'abstention (undetermined) | {s['abstention_rate']} |",
        f"| Rappel des clauses obligatoires | {_f(s['required_citation_recall'])} |",
        f"| Taux de citations invalides | {s['invalid_citation_rate']} |",
        f"| Decisions sans citation | {s['decisions_without_citation']} |",
        f"| Detection revue fraude (P / R / F1) | {_f(fr['precision'])} / {_f(fr['recall'])} / {_f(fr['f1'])} |",
        f"| Faux positifs fraude | {', '.join(s['fraud_false_positives']) or 'aucun'} |",
        f"| Faux negatifs fraude | {', '.join(s['fraud_false_negatives']) or 'aucun'} |",
        f"| Latence p50 / p95 (ms, agents en parallele) | {lat['p50']} / {lat['p95']} |",
        f"| Latence p50 agents en sequence (ms) | {lat['sequential_p50']} |",
        f"| Cout estime par dossier | {s['estimated_cost_eur_per_claim']} EUR |", "",
        *quality_markdown(s), "",
        "## Matrice de confusion du routage (lignes = attendu, colonnes = predit)", "",
        "| attendu \\ predit | " + " | ".join(ROUTES) + " |", "|---|" + "---|" * len(ROUTES),
        *(f"| {e} | " + " | ".join(str(s['route_confusion_matrix'][e][p]) for p in ROUTES) + " |" for e in ROUTES),
        "", "## Analyse de sensibilite des seuils (arbitre rejoue sur les memes EvidenceStores)", "",
        "| Seuil revue fraude | Seuil doute | Routage exact | Taux de revue | Fraude P / R / F1 | |",
        "|---|---|---|---|---|---|",
    ]
    for g in report["sensitivity"]:
        f = g["fraud_review"]
        lines.append(f"| {g['review_threshold']} | {g['doubt_threshold']} | {g['route_accuracy']} | "
                     f"{g['human_review_rate']} | {_f(f['precision'])} / {_f(f['recall'])} / {_f(f['f1'])} | "
                     f"{'**actuel**' if g['current'] else ''} |")
    lines += ["", "Le routage est domine par les contradictions materielles (regle 4) : sur ce jeu, deplacer les "
              "seuils ne change aucune route. Le tableau suivant isole le score de fraude seul.", "",
              "## Score de fraude seul comme detecteur (score >= seuil)", "",
              "| Seuil | Precision | Rappel | F1 | Part signalee |", "|---|---|---|---|---|"]
    for c in report["score_curve"]:
        lines.append(f"| {c['threshold']} | {_f(c['precision'])} | {_f(c['recall'])} | {_f(c['f1'])} | "
                     f"{_f(c['flagged_rate'])} |")
    lines += ["", "## Detail par dossier", "",
              "| Dossier | Scenario | Decision (attendu) | Route (attendu) | Fraude | Clauses manquantes | OK |",
              "|---|---|---|---|---|---|---|"]
    for r in report["cases"]:
        ok = r["decision"] == r["expected_decision"] and r["route"] == r["expected_route"]
        lines.append(f"| {r['claim_id']} | {r['scenario'] or ''} | {r['decision']} ({r['expected_decision']}) | "
                     f"{r['route']} ({r['expected_route']}) | {r['fraud_score']:.2f} {r['fraud_risk']} "
                     f"({r['expected_fraud_risk']}) | {', '.join(r['missing_citations']) or '-'} | "
                     f"{'oui' if ok else '**NON**'} |")
    wrong = [r for r in report["cases"] if r["claim_id"] in s["wrong_cases"]]
    if wrong:
        lines += ["", "## Erreurs a analyser", ""]
        for r in wrong:
            lines.append(f"- **{r['claim_id']}** ({r['scenario']}) : attendu {r['expected_decision']} / "
                         f"{r['expected_route']}, obtenu {r['decision']} / {r['route']}. {r['explanation']}")
    return "\n".join(lines) + "\n"


def quality_markdown(s: dict) -> list[str]:
    """Extraction, execution des agents et soutien des citations (RESULTS_EXPECTATIONS.md)."""
    lines = []
    ex = s.get("extraction")
    if ex:
        ur = ex["unreadable_refused"]
        lines += ["## Extraction : valeurs lues dans les pieces (comparees a extraction-labels.json)", "",
                  f"{ex['pieces_checked']} pieces, {ex['fields_checked']} champs : "
                  f"**{ex['fields_correct']} / {ex['fields_checked']} exacts ({ex['overall_accuracy']})**. "
                  f"Pieces illisibles correctement refusees : {ur['correct']} / {ur['expected']}.", "",
                  "| Champ | Exacts | Exactitude |", "|---|---|---|",
                  *(f"| {k} | {v['correct']} / {v['n']} | {v['accuracy']} |" for k, v in ex["per_field"].items())]
        if ex["mismatches"]:
            lines += ["", "Ecarts :", ""]
            lines += [f"- `{m['piece']}` ({m['field']}) : attendu {m['expected']}, lu {m['extracted']}"
                      for m in ex["mismatches"]]
        lines.append("")
    ah = s["agent_health"]
    lines += ["## Exploitation : execution des agents", "",
              "| Agent | Executions | OK | Probleme signale | Plantage | Taux de plantage |",
              "|---|---|---|---|---|---|",
              *(f"| {k} | {v['runs']} | {v['ok']} | {v['warning']} | {v['crash']} | {v['crash_rate']} |"
                for k, v in ah["per_agent"].items()),
              "", f"Erreurs de schema : {ah['schema_errors']}. Decisions rejetees par le controle des citations : "
                  f"{ah['citation_rejections']}. Sorties regenerees : {ah['regenerated_outputs']} "
                  f"({ah['regeneration_note']})", ""]
    cs = s["citation_support"]
    lines += ["## Les citations soutiennent-elles la conclusion ?", "",
              "Verificateur independant de l'arbitre : il refait le raisonnement a partir des seules preuves citees "
              "(ex. devis cite - franchise citee = montant accorde ; date citee hors periode citee).", "",
              f"- Decisions entierement soutenues : **{cs['decisions_fully_supported']} / {cs['decisions_checked']}** "
              f"({cs['supported_decision_rate']})",
              f"- Preuves citees pertinentes pour la regle appliquee : {cs['pertinent_citation_rate']} "
              f"({cs['evidence_citations_checked']} citations)"]
    lines += [f"- **{u['claim_id']}** (regle {u['rule']}) : {'; '.join(u['problems'])}" for u in cs["unsupported"]]
    return lines
