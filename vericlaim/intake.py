"""Reception et validation du dossier entrant.

Accepte les deux formats du kit :
- data/synthetic-dataset/claims.json (liste, politique referencee par policy_id) ;
- data/sample-claim/claim.json (objet, politique incluse dans le dossier).

Ce module ne lit aucune piece : il verifie seulement la structure, les types de
fichiers et leur presence. Les problemes sont rendus comme PipelineError, jamais
avales silencieusement.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from vericlaim.models import Attachment, Claim, ErrorCode, Incident, PipelineError, Policy

IMAGE_EXT = {".svg", ".png", ".jpg", ".jpeg", ".webp"}
DOCUMENT_EXT = {".txt", ".pdf", ".md"}

# Libelles libres -> codes de garantie de policies.json
COVERAGE_ALIASES = {
    "dommages collision": "collision_damage",
    "collision": "collision_damage",
    "vol": "theft",
    "bris de glace": "glass",
    "responsabilite civile": "third_party_liability",
}


def classify_attachment(path: str) -> str:
    ext = Path(path).suffix.lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext in DOCUMENT_EXT:
        return "document"
    return "unsupported"


def _parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def normalize_claim(raw: dict, base_dir: str | Path) -> tuple[Claim | None, Policy | None, list[PipelineError]]:
    """Transforme un dossier brut en Claim (+ Policy si incluse). Ne leve pas d'exception."""
    errors: list[PipelineError] = []

    def err(msg: str, ref: str | None = None) -> None:
        errors.append(PipelineError(code=ErrorCode.INVALID_INPUT, stage="intake", message=msg, source_ref=ref))

    if not isinstance(raw, dict) or not raw.get("claim_id"):
        err("Dossier sans claim_id ou mal forme.")
        return None, None, errors

    incident_raw = raw.get("incident") or {}
    if not isinstance(incident_raw, dict):
        err("Le champ incident doit etre un objet.", "incident")
        incident_raw = {}

    amount = raw.get("estimated_amount_eur", incident_raw.get("estimated_amount_eur"))
    if amount is not None and not isinstance(amount, (int, float)):
        err(f"Montant estime non numerique : {amount!r}.", "estimated_amount_eur")
        amount = None
    if isinstance(amount, (int, float)) and amount < 0:
        err(f"Montant estime negatif : {amount}.", "estimated_amount_eur")
        amount = None

    incident = Incident(
        date=incident_raw.get("date"),
        type=incident_raw.get("type"),
        description=incident_raw.get("description"),
        location=incident_raw.get("location"),
    )
    if incident.date and _parse_date(incident.date) is None:
        err(f"Date de sinistre illisible : {incident.date!r}.", "incident.date")
        incident.date = None

    base = Path(base_dir)
    attachments: list[Attachment] = []
    for item in raw.get("attachments") or []:
        path = item.get("path") if isinstance(item, dict) else item
        if not isinstance(path, str) or not path:
            err(f"Piece jointe mal decrite : {item!r}.")
            continue
        kind = classify_attachment(path)
        if kind == "unsupported":
            err(f"Type de fichier non supporte : {path}.", path)
        elif not (base / path).is_file():
            err(f"Piece jointe introuvable : {path}.", path)
            continue
        attachments.append(Attachment(path=path, kind=kind))

    policy = None
    policy_raw = raw.get("policy")
    if isinstance(policy_raw, dict) and policy_raw.get("policy_id"):
        coverage = policy_raw.get("coverage") or []
        coverage = [coverage] if isinstance(coverage, str) else coverage
        policy = Policy(
            policy_id=policy_raw["policy_id"],
            effective_from=policy_raw.get("effective_from"),
            effective_to=policy_raw.get("effective_to"),
            coverage=[COVERAGE_ALIASES.get(c.lower(), c) for c in coverage],
            deductible_eur=policy_raw.get("deductible_eur", 0),
        )

    claim = Claim(
        claim_id=str(raw["claim_id"]),
        policy_id=raw.get("policy_id") or (policy.policy_id if policy else None),
        incident=incident,
        estimated_amount_eur=amount,
        attachments=attachments,
        declared_at=raw.get("declared_at"),
        base_dir=str(base),
    )
    if not claim.policy_id:
        err("Aucune police rattachee au dossier.", "policy_id")
    return claim, policy, errors


def load_policies(path: str | Path) -> dict[str, Policy]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {p["policy_id"]: Policy(**p) for p in data}


def load_claims(path: str | Path) -> list[dict]:
    """Un fichier peut contenir un dossier (objet) ou plusieurs (liste)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data if isinstance(data, list) else [data]
