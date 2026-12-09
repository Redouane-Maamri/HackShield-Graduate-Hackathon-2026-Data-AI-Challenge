"""API VeriClaim (FastAPI) + interface web statique (web/).

    python -m vericlaim serve          ->  http://127.0.0.1:8000

La logique de decision reste dans `vericlaim/` ; cette couche ne fait qu'exposer
la chaine existante et stocker les actions de revue humaine.

Routes :
- GET  /api/claims                 boite de reception (tous les dossiers de demo, traites)
- GET  /api/claims/{id}            dossier complet : pieces, EvidenceStore, decision, lettre, revue
- POST /api/claims/process         traite un dossier soumis (panneau "what-if", cas degrade)
- POST /api/claims/{id}/review     action du gestionnaire (approve / reject / request_document)
- GET  /api/reviews                file de revue + piste d'audit
- GET  /api/metrics                metriques des jeux synthetique et holdout (results/)
- GET  /files/{path}               pieces jointes (chemin relatif a data/) (lecture seule, limitees au dossier data/)
"""

from __future__ import annotations

import copy
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from vericlaim.contract import ClauseRetriever, load_clauses
from vericlaim.history import HistoryIndex
from vericlaim.intake import load_policies
from vericlaim.letter import draft_letter
from vericlaim.pipeline import process_claim

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CONTRACT = DATA / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
REVIEWS_PATH = ROOT / "var" / "reviews.json"

DATASETS = {
    "synthetic": {"dir": DATA / "synthetic-dataset", "label": "Cas officiels"},
    "sample": {"dir": DATA / "sample-claim", "label": "Dossier demo du kit"},
    "holdout": {"dir": DATA / "eval-holdout", "label": "Jeu de test (holdout)"},
}

app = FastAPI(title="VeriClaim API", version="1.0", description=__doc__)
_lock = threading.Lock()
CLAUSES = {c.clause_id: c for c in load_clauses(CONTRACT)}
RETRIEVER = ClauseRetriever(list(CLAUSES.values()))


# ------------------------------------------------------------------ chargement des dossiers


def _load_dataset(key: str) -> dict:
    d = DATASETS[key]["dir"]
    policies = load_policies(DATA / "synthetic-dataset" / "policies.json")
    if (d / "policies.json").exists():
        policies.update(load_policies(d / "policies.json"))
    raw = json.loads((d / ("claim.json" if key == "sample" else "claims.json")).read_text("utf-8"))
    claims = raw if isinstance(raw, list) else [raw]
    expected = {}
    if (d / "expected-results.json").exists():
        expected = {e["claim_id"]: e for e in json.loads((d / "expected-results.json").read_text("utf-8"))}
    return {"policies": policies, "claims": claims, "expected": expected,
            "history": HistoryIndex.load(d / "history.json")}


LOADED = {k: _load_dataset(k) for k in DATASETS}
INDEX: dict[str, tuple[str, dict]] = {}  # claim_id -> (dataset, raw)
for _key, _ds in LOADED.items():
    for _c in _ds["claims"]:
        INDEX[_c["claim_id"]] = (_key, _c)
_CACHE: dict[str, dict] = {}


@app.on_event("startup")
def _warm_up() -> None:
    """Premier passage = imports (pypdf, sklearn) et cache disque : on le jette, pour que les
    temps affiches dans l'interface soient ceux d'un service demarre (documente dans le README)."""
    for cid in INDEX:
        _case(cid)
    _CACHE.clear()


def _attachments(raw: dict, dataset: str) -> list[dict]:
    out = []
    for a in raw.get("attachments") or []:
        p = a["path"] if isinstance(a, dict) else a
        ext = Path(p).suffix.lower()
        kind = "image" if ext in {".svg", ".png", ".jpg", ".jpeg", ".webp"} else (
            "pdf" if ext == ".pdf" else "document" if ext in {".txt", ".md"} else "unsupported")
        full = (DATASETS[dataset]["dir"] / p).resolve()
        preview = None
        if kind == "document" and full.is_file():
            preview = full.read_text("utf-8", errors="replace")[:1200]
        out.append({"path": p, "name": Path(p).name, "kind": kind, "exists": full.is_file(),
                    "url": "/files/" + full.relative_to(DATA.resolve()).as_posix() if full.is_relative_to(DATA.resolve())
                    else None, "preview": preview})
    return out


def _run(raw: dict, dataset: str) -> dict:
    ds = LOADED[dataset]
    store, decision = process_claim(raw, DATASETS[dataset]["dir"], ds["policies"], RETRIEVER, ds["history"])
    policy = ds["policies"].get(raw.get("policy_id", "")) if raw.get("policy_id") else None
    return {
        "claim_id": decision.claim_id,
        "dataset": dataset,
        "dataset_label": DATASETS[dataset]["label"],
        "claim": raw,
        "policy": policy.model_dump() if policy else raw.get("policy"),
        "expected": ds["expected"].get(decision.claim_id),
        "attachments": _attachments(raw, dataset),
        "decision": json.loads(decision.model_dump_json()),
        "store": json.loads(store.model_dump_json()) if store else None,
        "letter": draft_letter(decision),
        "clauses": {k: {"title": c.title, "text": c.text} for k, c in CLAUSES.items()},
        "processed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def _case(claim_id: str) -> dict:
    if claim_id not in INDEX:
        raise HTTPException(404, f"Dossier inconnu : {claim_id}")
    if claim_id not in _CACHE:
        dataset, raw = INDEX[claim_id]
        _CACHE[claim_id] = _run(copy.deepcopy(raw), dataset)
    return _CACHE[claim_id]


# ------------------------------------------------------------------ revue humaine


def _reviews() -> dict:
    if REVIEWS_PATH.is_file():
        return json.loads(REVIEWS_PATH.read_text("utf-8"))
    return {}


def _review_status(claim_id: str, route: str, reviews: dict) -> str:
    events = reviews.get(claim_id, [])
    if events:
        return events[-1]["action"]
    return "pending" if route != "automatic" else "auto"


class ReviewAction(BaseModel):
    action: Literal["approve", "reject", "request_document", "comment"]
    handler: str = Field(min_length=1, max_length=60)
    comment: str = Field(default="", max_length=2000)


class ProcessRequest(BaseModel):
    claim: dict
    dataset: Literal["synthetic", "sample", "holdout"] = "synthetic"


# ------------------------------------------------------------------ routes


@app.get("/api/claims")
def list_claims():
    reviews = _reviews()
    rows = []
    for cid in INDEX:
        c = _case(cid)
        d, raw = c["decision"], c["claim"]
        inc = raw.get("incident", {})
        rows.append({
            "claim_id": cid, "dataset": c["dataset"], "dataset_label": c["dataset_label"],
            "incident_date": inc.get("date"), "type": inc.get("type"),
            "declared_amount_eur": raw.get("estimated_amount_eur", inc.get("estimated_amount_eur")),
            "decision": d["decision"], "route": d["route"], "fraud_score": d["fraud_score"],
            "fraud_risk": d["fraud_risk"], "eligible_amount_eur": d["eligible_amount_eur"],
            "confidence": d["confidence"], "n_errors": len(d["errors"]),
            "review_status": _review_status(cid, d["route"], reviews),
            "scenario": (c["expected"] or {}).get("scenario"),
        })
    return rows


@app.get("/api/claims/{claim_id}")
def get_claim(claim_id: str):
    case = dict(_case(claim_id))
    case["review"] = _reviews().get(claim_id, [])
    case["review_status"] = _review_status(claim_id, case["decision"]["route"], _reviews())
    return case


@app.post("/api/claims/process")
def process(req: ProcessRequest):
    if not isinstance(req.claim, dict) or not req.claim.get("claim_id"):
        raise HTTPException(422, "Le dossier doit etre un objet JSON avec un claim_id.")
    return _run(copy.deepcopy(req.claim), req.dataset)


@app.post("/api/claims/{claim_id}/review")
def review(claim_id: str, action: ReviewAction):
    case = _case(claim_id)
    if case["decision"]["route"] == "automatic" and action.action != "comment":
        raise HTTPException(409, "Dossier traite automatiquement : seule une note peut etre ajoutee.")
    event = {"action": action.action, "handler": action.handler.strip(), "comment": action.comment.strip(),
             "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "system_route": case["decision"]["route"], "system_decision": case["decision"]["decision"]}
    with _lock:
        data = _reviews()
        data.setdefault(claim_id, []).append(event)
        REVIEWS_PATH.parent.mkdir(parents=True, exist_ok=True)
        REVIEWS_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
    return {"claim_id": claim_id, "events": data[claim_id],
            "review_status": _review_status(claim_id, case["decision"]["route"], data)}


@app.get("/api/reviews")
def reviews():
    data = _reviews()
    queue = [r for r in list_claims() if r["route"] != "automatic"]
    return {"queue": queue, "audit": [{"claim_id": cid, **e} for cid, evs in data.items() for e in evs]}


@app.get("/api/metrics")
def metrics():
    out = {}
    for name in ["synthetic-dataset", "eval-holdout", "eval-holdout-v0-baseline"]:
        p = ROOT / "results" / f"metrics-{name}.json"
        if p.is_file():
            out[name] = json.loads(p.read_text("utf-8"))
    return out


@app.get("/files/{path:path}")
def files(path: str):
    target = (DATA / path).resolve()
    if not target.is_relative_to(DATA.resolve()) or not target.is_file():
        raise HTTPException(404)
    return FileResponse(target)


@app.get("/")
def home():
    return RedirectResponse("/app/")


app.mount("/app", StaticFiles(directory=ROOT / "web", html=True), name="web")
