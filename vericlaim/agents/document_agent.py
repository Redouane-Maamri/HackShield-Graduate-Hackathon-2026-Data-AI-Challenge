"""Agent document : lit un devis de reparation (.txt, .md ou vrai .pdf) et en extrait
les champs utiles par expressions regulieres.

Choix : extraction deterministe plutot que LLM. Elle est gratuite, instantanee,
et chaque valeur pointe vers la ligne exacte du document (tracabilite). Limite
assumee : un devis a la mise en page tres differente ne sera pas lu -> l'erreur
`extraction_failed` est alors levee et le dossier part en revue humaine.
"""

from __future__ import annotations

import re
from pathlib import Path

from vericlaim.agents.form_agent import detect_zones
from vericlaim.models import ErrorCode, Evidence, PipelineError

AMOUNT_RE = re.compile(
    r"(?:montant\s+total|total\s+amount|total)\s*(ttc|ht)?\s*[:=]\s*([\d\s.,]+?)\s*(?:eur|€)", re.IGNORECASE)
AMOUNT_PREFERENCE = {"ttc": 0, None: 1, "ht": 2}  # on paie le TTC ; le HT seulement a defaut

FIELDS = {
    "estimate_date": r"(?:date\s+du\s+devis|estimate\s+date|date)\s*[:=]\s*(\d{4}-\d{2}-\d{2})",
    "zone": r"(?:zone|area)\s*[:=]\s*(.+)",
    "reference": r"(?:reference|ref\.?)\s*[:=]\s*([A-Za-z0-9-]+)",
}


def read_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    return path.read_text(encoding="utf-8", errors="replace")


def _slug(path: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", Path(path).stem.lower()).strip("-")


def _to_number(raw: str) -> float | None:
    """Gere 1850 / 1 850 / 1850,50 / 1.850,00 (format europeen) / 1,850.00 (format anglais).
    Quand les deux separateurs sont presents, le dernier est le separateur decimal."""
    s = raw.strip().replace(" ", "").replace(" ", "")
    if "," in s and "." in s:
        decimal = "," if s.rfind(",") > s.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        s = s.replace(thousands, "").replace(decimal, ".")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = s.replace(",", "") if len(tail) == 3 and head else s.replace(",", ".")  # 1,850 vs 1850,5
    elif s.count(".") == 1 and len(s.split(".")[1]) == 3:
        s = s.replace(".", "")  # 1.850 = mille huit cent cinquante
    try:
        return float(s)
    except ValueError:
        return None


def extract_amount(text: str) -> tuple[float | None, str | None]:
    """Montant total du devis : TTC prioritaire, puis total sans precision, puis HT."""
    candidates = []
    for m in AMOUNT_RE.finditer(text):
        qualifier = m.group(1).lower() if m.group(1) else None
        value = _to_number(m.group(2))
        if value is not None:
            candidates.append((AMOUNT_PREFERENCE[qualifier], value, qualifier))
    if not candidates:
        return None, None
    _, value, qualifier = min(candidates, key=lambda c: c[0])
    return value, qualifier


def run(path: Path, rel_path: str) -> tuple[list[Evidence], list[PipelineError]]:
    stage = "document_agent"
    try:
        text = read_text(path)
    except Exception as exc:  # fichier corrompu, PDF chiffre, ...
        return [], [PipelineError(code=ErrorCode.LOW_QUALITY, stage=stage,
                                  message=f"Document illisible ({type(exc).__name__}).", source_ref=rel_path)]
    if len(text.strip()) < 20:
        return [], [PipelineError(code=ErrorCode.LOW_QUALITY, stage=stage,
                                  message="Document vide ou quasi vide.", source_ref=rel_path)]

    found: dict[str, str] = {}
    for name, pattern in FIELDS.items():
        m = re.search(pattern, text, flags=re.IGNORECASE)
        if m:
            found[name] = m.group(1).strip()

    slug = _slug(rel_path)
    ev: list[Evidence] = []
    errors: list[PipelineError] = []

    amount, qualifier = extract_amount(text)
    if amount is not None:
        label = f" {qualifier.upper()}" if qualifier else ""
        ev.append(Evidence(
            evidence_id=f"ev-pdf-{slug}-amount", source_type="pdf", source_ref=f"{rel_path}#montant",
            claim=f"Le devis indique un montant total{label} de {amount:g} EUR.",
            confidence=0.99 if qualifier != "ht" else 0.8,
            attributes={"field": "estimate_amount", "amount_eur": amount, "tax": qualifier, "document": rel_path},
        ))
    else:
        errors.append(PipelineError(code=ErrorCode.EXTRACTION_FAILED, stage=stage,
                                    message="Montant du devis introuvable.", source_ref=rel_path))

    if "estimate_date" in found:
        ev.append(Evidence(
            evidence_id=f"ev-pdf-{slug}-date", source_type="pdf", source_ref=f"{rel_path}#date",
            claim=f"Le devis est date du {found['estimate_date']}.", confidence=0.99,
            attributes={"field": "estimate_date", "estimate_date": found["estimate_date"], "document": rel_path},
        ))

    if "zone" in found:
        ev.append(Evidence(
            evidence_id=f"ev-pdf-{slug}-zone", source_type="pdf", source_ref=f"{rel_path}#zone",
            claim=f"Le devis porte sur : {found['zone']}.", confidence=0.95,
            attributes={"field": "estimate_zone", "zone_text": found["zone"],
                        "zones": detect_zones(found["zone"]), "document": rel_path},
        ))

    if "reference" in found:
        ev.append(Evidence(
            evidence_id=f"ev-pdf-{slug}-reference", source_type="pdf", source_ref=f"{rel_path}#reference",
            claim=f"Reference du devis : {found['reference']}.", confidence=0.99,
            attributes={"field": "estimate_reference", "reference": found["reference"], "document": rel_path},
        ))
    return ev, errors
