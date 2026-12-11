"""Agent image : decide si une photo montre un dommage, ou, et avec quelle confiance.

Trois briques, choisies selon le fichier :

1. **SVG (cas synthetiques du kit)** - analyse du contenu vectoriel : on cherche
   les formes de couleur "marqueur de dommage" (rouge sature) et on lit le
   titre/description d'accessibilite. Les deux lectures sont recoupees ; si elles
   divergent, la confiance baisse. C'est un substitut transparent pour les
   illustrations du kit, pas un modele de vision.
2. **Controles qualite et fraude des photos (PNG/JPG), toujours actifs** -
   resolution, nettete (variance du Laplacien), date EXIF de prise de vue,
   empreintes sha256 + perceptuelle (photo reutilisee, voir `vericlaim/history.py`).
   Une photo trop petite ou floue -> `low_quality` -> revue humaine.
3. **Classifieur de dommages VehiDE (optionnel)** - modele ONNX entraine avec
   `notebooks/vehide_damage_classifier.ipynb`. Sans modele installe, la photo
   n'est PAS devinee : `extraction_failed`, et le dossier part en revue humaine si
   cette preuve etait necessaire. Avec modele, une prediction sous le seuil de
   confiance devient `low_quality` (jamais une supposition).
"""

from __future__ import annotations

import hashlib
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

from vericlaim.agents.form_agent import detect_zones
from vericlaim.models import ErrorCode, Evidence, PipelineError

NO_DAMAGE_WORDS = ["sans dommage", "intact", "intacte", "no damage", "undamaged"]
DAMAGE_WORDS = ["dommage", "damage", "zone rouge", "choc", "rayure", "enfonc", "scratch", "dent"]
RASTER_EXT = {".png", ".jpg", ".jpeg", ".webp"}

MIN_SIDE_PX = 320          # en dessous, une photo de sinistre est inexploitable
MIN_SHARPNESS = 15.0       # variance du Laplacien (niveaux de gris 0-255) ; en dessous = flou
MIN_MODEL_CONFIDENCE = 0.55
DEFAULT_MODEL = Path(__file__).resolve().parents[2] / "models" / "damage_classifier.onnx"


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


# ------------------------------------------------------------------ empreintes / qualite


def fingerprints(path: Path) -> dict:
    """sha256 (tous fichiers) + ahash perceptuel 64 bits (photos raster)."""
    data = path.read_bytes()
    out: dict = {"sha256": hashlib.sha256(data).hexdigest()}
    if path.suffix.lower() in RASTER_EXT:
        from PIL import Image

        import numpy as np

        with Image.open(path) as im:
            px = np.asarray(im.convert("L").resize((8, 8), Image.Resampling.LANCZOS), dtype=np.float32).ravel()
        mean = sum(px) / 64
        out["ahash"] = f"{int(''.join('1' if p > mean else '0' for p in px), 2):016x}"
    return out


def photo_quality(path: Path) -> dict:
    """Resolution, nettete (variance du Laplacien) et date EXIF de prise de vue."""
    import numpy as np
    from PIL import Image

    with Image.open(path) as im:
        width, height = im.size
        exif = im.getexif()
        raw_date = exif.get(36867) or exif.get_ifd(0x8769).get(36867) or exif.get(306)  # DateTimeOriginal / DateTime
        gray = np.asarray(im.convert("L").resize((min(width, 640), int(height * min(width, 640) / width))),
                          dtype=np.float32)
    lap = (gray[1:-1, :-2] + gray[1:-1, 2:] + gray[:-2, 1:-1] + gray[2:, 1:-1] - 4 * gray[1:-1, 1:-1])
    exif_date = None
    if raw_date:
        try:
            exif_date = datetime.strptime(str(raw_date).strip()[:19], "%Y:%m:%d %H:%M:%S").date().isoformat()
        except ValueError:
            exif_date = None
    return {"width": width, "height": height, "sharpness": round(float(lap.var()), 1), "exif_date": exif_date}


# ------------------------------------------------------------------ moteurs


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


def model_path() -> Path:
    return Path(os.environ.get("VERICLAIM_VISION_MODEL", DEFAULT_MODEL))


def analyse_photo(path: Path) -> dict | None:
    """Classifieur VehiDE (ONNX). Renvoie None si le modele n'est pas disponible."""
    mp = model_path()
    if not mp.is_file():
        return None
    from vericlaim.agents.vision_model import classify  # import paresseux : onnxruntime est optionnel

    return classify(path, mp)


def run(path: Path, rel_path: str) -> tuple[list[Evidence], list[PipelineError]]:
    stage = "image_agent"
    slug = _slug(rel_path)
    errors: list[PipelineError] = []
    extra: dict = {}
    try:
        extra.update(fingerprints(path))
        if path.suffix.lower() == ".svg":
            result, engine = analyse_svg(path), "svg-vector-analysis"
        else:
            quality = photo_quality(path)
            extra.update(quality)
            if min(quality["width"], quality["height"]) < MIN_SIDE_PX:
                errors.append(PipelineError(code=ErrorCode.LOW_QUALITY, stage=stage, source_ref=rel_path,
                                            message=f"Photo trop petite ({quality['width']}x{quality['height']} px)."))
            elif quality["sharpness"] < MIN_SHARPNESS:
                errors.append(PipelineError(code=ErrorCode.LOW_QUALITY, stage=stage, source_ref=rel_path,
                                            message=f"Photo floue (nettete {quality['sharpness']} < {MIN_SHARPNESS})."))
            result, engine = analyse_photo(path), "vehide-onnx-classifier"
    except Exception as exc:
        return [], [PipelineError(code=ErrorCode.LOW_QUALITY, stage=stage,
                                  message=f"Image illisible ({type(exc).__name__}).", source_ref=rel_path)]

    if result is None:
        # Pas de modele : on garde les controles (empreinte, EXIF) comme preuve, sans conclure sur le dommage.
        errors.append(PipelineError(code=ErrorCode.EXTRACTION_FAILED, stage=stage, source_ref=rel_path,
                                    message="Aucun modele de vision installe : le dommage n'est pas evalue "
                                            "(voir notebooks/vehide_damage_classifier.ipynb)."))
        return [Evidence(evidence_id=f"ev-image-{slug}-checks", source_type="image", source_ref=rel_path,
                         claim="Photo recue ; controles de qualite effectues, dommage non evalue (pas de modele).",
                         confidence=0.9, attributes={"field": "image_checks", "document": rel_path, **extra})], errors

    if result["confidence"] < MIN_MODEL_CONFIDENCE:
        errors.append(PipelineError(code=ErrorCode.LOW_QUALITY, stage=stage, source_ref=rel_path,
                                    message=f"Prediction du modele de vision trop incertaine "
                                            f"({result['confidence']:.2f} < {MIN_MODEL_CONFIDENCE})."))

    zones = result.get("zones") or []
    where = f" (zone : {', '.join(zones)})" if zones else ""
    kind = f" de type {result.get('damage_label') or result['damage_type']}" if result.get("damage_type") else ""
    claim = (f"L'image montre un dommage visible{kind}{where}." if result["damage_visible"]
             else (f"Le modele de vision ne reconnait aucun type de dommage avec certitude{where}."
                   if engine == "vehide-onnx-classifier" else f"L'image ne montre pas de dommage notable{where}."))
    attributes = {"field": "image_damage", "engine": engine, "document": rel_path, **extra,
                  "model_threshold": MIN_MODEL_CONFIDENCE if engine != "svg-vector-analysis" else None,
                  **{k: v for k, v in result.items() if k != "confidence"}}
    return [Evidence(evidence_id=f"ev-image-{slug}", source_type="image", source_ref=rel_path,
                     claim=claim, confidence=round(result["confidence"], 3), attributes=attributes)], errors
