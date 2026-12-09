"""API VeriClaim (FastAPI) + interface web statique (web/).

    python -m vericlaim serve          ->  http://127.0.0.1:8000

La logique de decision reste dans `vericlaim/` ; cette couche ne fait qu'exposer
la chaine existante et stocker les actions de revue humaine.

Routes :
- GET  /api/claims                 boite de reception (tous les dossiers de demo, traites)
- GET  /api/claims/{id}            dossier complet : pieces, EvidenceStore, decision, lettre, revue
- POST /api/claims/process         traite un dossier soumis (panneau "what-if", cas degrade)
- POST /api/claims/submit          depot d'un nouveau dossier : formulaire + pieces jointes (photo, devis)
- GET  /api/policies               polices disponibles (liste deroulante du formulaire de depot)
- POST /api/claims/{id}/review     action du gestionnaire (approve / reject / request_document)
- GET  /api/reviews                file de revue + piste d'audit
- GET  /api/metrics                metriques des jeux synthetique et holdout (results/)
- GET  /files/{path}               pieces jointes (chemin relatif a data/) (lecture seule, limitees au dossier data/)
- GET  /uploads/{path}             pieces deposees via le formulaire (var/uploads/, lecture seule)
"""

from __future__ import annotations

import base64
import binascii
import copy
import json
import re
import secrets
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
UPLOADS = ROOT / "var" / "uploads"  # ignore par git : les depots ne partent jamais dans le depot

# Depot en ligne : formats acceptes a la reception. .docx est accepte expres : la chaine doit le
# signaler comme format non supporte (cas degrade observable), pas le refuser en silence.
UPLOAD_EXTENSIONS = {".svg", ".png", ".jpg", ".jpeg", ".webp", ".pdf", ".txt", ".docx"}
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_FILES = 6
# Une piece deposee n'est jamais executee ; servie en retour, elle ne peut pas lancer de script (SVG).
SAFE_FILE_HEADERS = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:",
                     "X-Content-Type-Options": "nosniff"}

DATASETS = {
    "synthetic": {"dir": DATA / "synthetic-dataset", "label": "Cas officiels"},
    "sample": {"dir": DATA / "sample-claim", "label": "Dossier demo du kit"},
    "holdout": {"dir": DATA / "eval-holdout", "label": "Jeu de test (holdout)"},
    "upload": {"dir": UPLOADS, "label": "Déposé en ligne"},
}

app = FastAPI(title="VeriClaim API", version="1.0", description=__doc__)
_lock = threading.Lock()
CLAUSES = {c.clause_id: c for c in load_clauses(CONTRACT)}
RETRIEVER = ClauseRetriever(list(CLAUSES.values()))


# ------------------------------------------------------------------ chargement des dossiers


def _load_uploads() -> dict:
    """Dossiers deposes en ligne : un sous-dossier par dossier, avec claim.json et ses pieces."""
    policies = load_policies(DATA / "synthetic-dataset" / "policies.json")
    policies.update(load_policies(DATA / "eval-holdout" / "policies.json"))
    claims = []
    for f in sorted(UPLOADS.glob("*/claim.json")) if UPLOADS.is_dir() else []:
        try:
            claims.append(json.loads(f.read_text("utf-8")))
        except (OSError, ValueError):
            continue
    # L'historique des sinistres regles permet de reconnaitre une photo deja payee.
    return {"policies": policies, "claims": claims, "expected": {},
            "history": HistoryIndex.load(DATA / "eval-holdout" / "history.json")}


def _load_dataset(key: str) -> dict:
    if key == "upload":
        return _load_uploads()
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
        url = None
        if full.is_relative_to(DATA.resolve()):
            url = "/files/" + full.relative_to(DATA.resolve()).as_posix()
        elif full.is_relative_to(UPLOADS.resolve()):
            url = "/uploads/" + full.relative_to(UPLOADS.resolve()).as_posix()
        out.append({"path": p, "name": Path(p).name, "kind": kind, "exists": full.is_file(),
                    "url": url, "preview": preview})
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
    dataset: Literal["synthetic", "sample", "holdout", "upload"] = "synthetic"


class UploadedFile(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1)


class SubmitRequest(BaseModel):
    """Declaration de sinistre telle que le client la remplit, avec ses pieces jointes."""
    policy_id: str = Field(min_length=1, max_length=60)
    incident_date: str = Field(min_length=1, max_length=20)
    incident_type: Literal["", "collision", "mechanical_failure", "glass", "theft"] = ""
    description: str = Field(default="", max_length=2000)
    estimated_amount_eur: float | None = Field(default=None, ge=0, le=1_000_000)
    files: list[UploadedFile] = Field(default_factory=list, max_length=MAX_FILES)


def _safe_name(name: str, taken: set[str]) -> str:
    """Nom de fichier sans chemin ni caractere special (pas de ../, pas de fichier cache)."""
    stem, ext = Path(Path(name.replace("\\", "/")).name).stem, Path(name).suffix.lower()
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-.")[:60] or "piece"
    candidate, i = f"{stem}{ext}", 2
    while candidate in taken:
        candidate, i = f"{stem}-{i}{ext}", i + 1
    taken.add(candidate)
    return candidate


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


@app.get("/api/policies")
def policies():
    pol = LOADED["upload"]["policies"]
    return [p.model_dump() for p in sorted(pol.values(), key=lambda p: p.policy_id)]


@app.post("/api/claims/submit")
def submit(req: SubmitRequest):
    """Reception d'un dossier depose en ligne : on enregistre les pieces, puis la chaine habituelle
    (intake -> agents -> EvidenceStore -> arbitre aveugle) le traite comme n'importe quel dossier."""
    decoded = []
    for f in req.files:
        ext = Path(f.name).suffix.lower()
        if ext not in UPLOAD_EXTENSIONS:
            raise HTTPException(422, f"Format refuse : {f.name} (acceptes : {', '.join(sorted(UPLOAD_EXTENSIONS))}).")
        try:
            data = base64.b64decode(f.content_base64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, f"Contenu illisible pour {f.name}.") from None
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(413, f"{f.name} depasse {MAX_FILE_BYTES // (1024 * 1024)} Mo.")
        decoded.append((f.name, data))

    stamp = datetime.now(timezone.utc)
    claim_id = f"CLM-WEB-{stamp:%Y%m%d-%H%M%S}-{secrets.token_hex(2).upper()}"
    folder = UPLOADS / claim_id
    folder.mkdir(parents=True, exist_ok=False)
    taken: set[str] = set()
    attachments = []
    for name, data in decoded:
        safe = _safe_name(name, taken)
        (folder / safe).write_bytes(data)
        attachments.append(f"{claim_id}/{safe}")

    incident = {"date": req.incident_date.strip(), "description": req.description.strip()}
    if req.incident_type:
        incident["type"] = req.incident_type
    raw = {"claim_id": claim_id, "policy_id": req.policy_id.strip(), "incident": incident,
           "attachments": attachments, "reported_by": "policyholder",
           "declared_at": stamp.date().isoformat()}
    if req.estimated_amount_eur is not None:
        raw["estimated_amount_eur"] = req.estimated_amount_eur
    (folder / "claim.json").write_text(json.dumps(raw, indent=2, ensure_ascii=False), "utf-8")

    with _lock:
        LOADED["upload"]["claims"].append(raw)
        INDEX[claim_id] = ("upload", raw)
    return get_claim(claim_id)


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


@app.get("/uploads/{path:path}")
def uploads(path: str):
    target = (UPLOADS / path).resolve()
    if not target.is_relative_to(UPLOADS.resolve()) or not target.is_file() or target.name == "claim.json":
        raise HTTPException(404)
    return FileResponse(target, headers=SAFE_FILE_HEADERS)


@app.get("/")
def home():
    return RedirectResponse("/app/")


app.mount("/app", StaticFiles(directory=ROOT / "web", html=True), name="web")
