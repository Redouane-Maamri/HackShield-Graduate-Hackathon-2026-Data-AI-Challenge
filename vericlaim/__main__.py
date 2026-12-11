"""Ligne de commande.

    python -m vericlaim run data/synthetic-dataset/claims.json
    python -m vericlaim evaluate data/synthetic-dataset
    python -m vericlaim run data/sample-claim/claim.json
    python -m vericlaim metrics            # les deux jeux + toutes les metriques du rapport
    python -m vericlaim serve              # API + interface web (http://localhost:8000)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vericlaim.contract import ClauseRetriever, load_clauses
from vericlaim.history import HistoryIndex
from vericlaim.intake import load_claims, load_policies
from vericlaim.pipeline import process_claim

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONTRACT = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
DEFAULT_POLICIES = ROOT / "data" / "synthetic-dataset" / "policies.json"


def run_file(claims_path: Path, policies_path: Path | None, contract_path: Path, out_dir: Path | None):
    policies_path = policies_path or (claims_path.parent / "policies.json")
    policies = load_policies(policies_path if policies_path.exists() else DEFAULT_POLICIES)
    retriever = ClauseRetriever(load_clauses(contract_path))
    history = HistoryIndex.load(claims_path.parent / "history.json")
    results = []
    for raw in load_claims(claims_path):
        store, decision = process_claim(raw, claims_path.parent, policies, retriever, history)
        results.append((store, decision))
        if out_dir:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{decision.claim_id}.decision.json").write_text(
                decision.model_dump_json(indent=2), encoding="utf-8")
            if store:
                (out_dir / f"{decision.claim_id}.evidence-store.json").write_text(
                    store.model_dump_json(indent=2), encoding="utf-8")
    return results


MODEL_RELEASE_URL = ("https://github.com/Redouane-Maamri/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge"
                     "/releases/download/vehide-model-v1")
MODEL_FILES = ["damage_classifier.onnx", "damage_classifier.labels.json"]


def download_model(base_url: str, dest: Path) -> None:
    """Telecharge le modele ONNX et ses etiquettes depuis la Release GitHub (fichiers ignores par git)."""
    import urllib.request

    dest.mkdir(parents=True, exist_ok=True)
    for name in MODEL_FILES:
        url = f"{base_url.rstrip('/')}/{name}"
        tmp = dest / (name + ".part")
        try:
            with urllib.request.urlopen(url, timeout=120) as r, tmp.open("wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            raise SystemExit(f"Echec du telechargement de {url} : {exc}")
        tmp.replace(dest / name)
        print(f"{dest / name} ({(dest / name).stat().st_size / 1e6:.1f} Mo)")
    print("Modele installe. Il faut aussi : pip install -r requirements-vision.txt")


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
    p_met = sub.add_parser("metrics", help="evaluer synthetic-dataset ET eval-holdout (toutes les metriques)")
    p_met.add_argument("--out", type=Path, default=ROOT / "results")
    p_srv = sub.add_parser("serve", help="lancer l'API et l'interface web")
    p_srv.add_argument("--port", type=int, default=8000)
    p_srv.add_argument("--host", default="127.0.0.1")
    p_dl = sub.add_parser("download-model", help="telecharger le classifieur VehiDE (GitHub Release) dans models/")
    p_dl.add_argument("--url", default=MODEL_RELEASE_URL)
    args = parser.parse_args()

    if args.cmd == "download-model":
        download_model(args.url, ROOT / "models")
        return
    if args.cmd == "serve":
        import uvicorn

        print(f"VeriClaim : http://{args.host}:{args.port}")
        uvicorn.run("api:app", host=args.host, port=args.port, app_dir=str(ROOT))
        return
    if args.cmd == "metrics":
        from vericlaim.evaluate import evaluate_dir

        for name in ["synthetic-dataset", "eval-holdout"]:
            s = evaluate_dir(ROOT / "data" / name, DEFAULT_CONTRACT, args.out)["summary"]
            fr = s["fraud_review_detection"]
            print(f"{name:18} decision+route {s['decision_and_route_accuracy']}  revue {s['human_review_rate']}  "
                  f"fraude P/R/F1 {fr['precision']}/{fr['recall']}/{fr['f1']}  p50 {s['latency_ms']['p50']} ms  "
                  f"erreurs {s['wrong_cases'] or '-'}")
        print(f"\nRapports : {args.out}/metrics-*.md")
        return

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
