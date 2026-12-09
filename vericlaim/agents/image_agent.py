"""Agent image : decide si une photo montre un dommage, ou, et avec quelle confiance.

Deux moteurs, choisis selon le fichier :

1. **SVG (cas synthetiques du kit)** - analyse du contenu vectoriel : on cherche
   les formes de couleur "marqueur de dommage" (rouge sature) et on lit le
   titre/description d'accessibilite. Les deux lectures sont recoupees ; si elles
   divergent, la confiance baisse. C'est un substitut transparent pour les
   illustrations du kit, pas un modele de vision.
2. **Photo (PNG/JPG, ex. VehiDE)** - classifieur de dommages entraine sur VehiDE
   et exporte en ONNX (voir notebooks/). S'il n'est pas installe, l'image n'est
   PAS devinee : une erreur `extraction_failed` est rendue et le dossier part en
   revue humaine si cette preuve etait necessaire.
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from vericlaim.agents.form_agent import detect_zones
from vericlaim.models import ErrorCode, Evidence, PipelineError

NO_DAMAGE_WORDS = ["sans dommage", "intact", "intacte", "no damage", "undamaged"]
DAMAGE_WORDS = ["dommage", "damage", "zone rouge", "choc", "rayure", "enfonc", "scratch", "dent"]


def _slug(path: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", Path(path).stem.lower()).strip("-")


def _is_damage_red(hex_color: str) -> bool:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return False
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return r > 150 and r - max(g, b) > 80


def analyse_svg(path: Path) -> dict:
    root = ET.parse(path).getroot()
    texts, red_shapes = [], 0
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag in ("title", "desc") and el.text:
            texts.append(el.text.strip())
        for attr in ("fill", "stroke"):
            value = el.get(attr, "")
            if value.startswith("#") and _is_damage_red(value):
                red_shapes += 1
    caption = " ".join(texts)
    low = caption.lower()
    if any(w in low for w in NO_DAMAGE_WORDS):
        caption_says = False
    elif any(w in low for w in DAMAGE_WORDS):
        caption_says = True
    else:
        caption_says = None
    visual_says = red_shapes > 0
    agree = caption_says is None or caption_says == visual_says
    return {
        "damage_visible": visual_says,
        "red_marker_shapes": red_shapes,
        "caption": caption,
        "caption_says_damage": caption_says,
        "zones": detect_zones(caption),
        "confidence": 0.9 if agree and caption_says is not None else (0.75 if agree else 0.5),
    }


def analyse_photo(path: Path) -> dict | None:
    """Classifieur VehiDE (ONNX). Renvoie None si le modele n'est pas disponible."""
    model_path = os.environ.get("VERICLAIM_VISION_MODEL", "models/damage_classifier.onnx")
    if not Path(model_path).is_file():
        return None
    from vericlaim.agents.vision_model import classify  # import paresseux : dependances lourdes

    return classify(path, model_path)


def run(path: Path, rel_path: str) -> tuple[list[Evidence], list[PipelineError]]:
    stage = "image_agent"
    slug = _slug(rel_path)
    try:
        if path.suffix.lower() == ".svg":
            result, engine = analyse_svg(path), "svg-vector-analysis"
        else:
            result, engine = analyse_photo(path), "vehide-classifier"
    except Exception as exc:
        return [], [PipelineError(code=ErrorCode.LOW_QUALITY, stage=stage,
                                  message=f"Image illisible ({type(exc).__name__}).", source_ref=rel_path)]
    if result is None:
        return [], [PipelineError(code=ErrorCode.EXTRACTION_FAILED, stage=stage,
                                  message="Aucun modele de vision disponible pour cette photo.", source_ref=rel_path)]

    zones = result.get("zones") or []
    where = f" (zone : {', '.join(zones)})" if zones else ""
    claim = (f"L'image montre un dommage visible{where}." if result["damage_visible"]
             else f"L'image ne montre pas de dommage notable{where}.")
    attributes = {"field": "image_damage", "engine": engine, "document": rel_path,
                  **{k: v for k, v in result.items() if k != "confidence"}}
    return [Evidence(evidence_id=f"ev-image-{slug}", source_type="image", source_ref=rel_path,
                     claim=claim, confidence=result["confidence"], attributes=attributes)], []
