"""Ligne de commande.

    python -m vericlaim run data/synthetic-dataset/claims.json
    python -m vericlaim evaluate data/synthetic-dataset
    python -m vericlaim run data/sample-claim/claim.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vericlaim.contract import ClauseRetriever, load_clauses
from vericlaim.intake import load_claims, load_policies
from vericlaim.pipeline import process_claim

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONTRACT = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
DEFAULT_POLICIES = ROOT / "data" / "synthetic-dataset" / "policies.json"


def run_file(claims_path: Path, policies_path: Path | None, contract_path: Path, out_dir: Path | None):
    policies_path = policies_path or (claims_path.parent / "policies.json")
    policies = load_policies(policies_path if policies_path.exists() else DEFAULT_POLICIES)
    retriever = ClauseRetriever(load_clauses(contract_path))
    results = []
    for raw in load_claims(claims_path):
        store, decision = process_claim(raw, claims_path.parent, policies, retriever)
        results.append((store, decision))
        if out_dir:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{decision.claim_id}.decision.json").write_text(
                decision.model_dump_json(indent=2), encoding="utf-8")
            if store:
                (out_dir / f"{decision.claim_id}.evidence-store.json").write_text(
                    store.model_dump_json(indent=2), encoding="utf-8")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(prog="vericlaim", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_run = sub.add_parser("run", help="traiter un fichier de dossiers")
    p_run.add_argument("claims", type=Path)
    p_run.add_argument("--policies", type=Path)
    p_run.add_argument("--contract", type=Path, default=DEFAULT_CONTRACT)
    p_run.add_argument("--out", type=Path, default=ROOT / "results" / "runs")
    p_run.add_argument("--json", action="store_true", help="afficher les decisions completes")
    p_eval = sub.add_parser("evaluate", help="comparer aux resultats attendus et calculer les metriques")
    p_eval.add_argument("dataset_dir", type=Path)
    p_eval.add_argument("--contract", type=Path, default=DEFAULT_CONTRACT)
    p_eval.add_argument("--out", type=Path, default=ROOT / "results")
    args = parser.parse_args()

    if args.cmd == "run":
        for _, d in run_file(args.claims, args.policies, args.contract, args.out):
            if args.json:
                print(d.model_dump_json(indent=2))
            else:
                print(f"{d.claim_id:14} {d.decision:12} {d.route:13} fraude={d.fraud_score:.2f} ({d.fraud_risk:7}) "
                      f"conf={d.confidence:.2f} montant={d.eligible_amount_eur} cite={[c for c in d.citations if c.startswith('C-')]}")
        print(f"\nSorties detaillees : {args.out}")
    else:
        from vericlaim.evaluate import evaluate_dir

        report = evaluate_dir(args.dataset_dir, args.contract, args.out)
        print(json.dumps(report["summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
