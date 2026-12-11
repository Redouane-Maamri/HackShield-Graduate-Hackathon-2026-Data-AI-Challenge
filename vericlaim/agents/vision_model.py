"""Inference du classifieur de dommages VehiDE exporte en ONNX.

Le modele est produit par `notebooks/vehide_damage_classifier.ipynb` :
- sortie `damage` : probabilites (sigmoide) par type de dommage VehiDE (multi-etiquette) ;
- sortie `severity` : probabilites (softmax) minor / moderate / severe, derivees pendant
  l'entrainement de la surface endommagee annotee.
Les noms des classes sont lus dans `<modele>.labels.json`.

Dependance optionnelle : `pip install onnxruntime`. Sans elle (ou sans modele),
l'agent image ne devine rien et le dossier part en revue humaine.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
DAMAGE_THRESHOLD = 0.5


@lru_cache(maxsize=2)
def _session(model_path: str):
    import onnxruntime as ort

    labels = json.loads(Path(model_path).with_suffix(".labels.json").read_text("utf-8"))
    return ort.InferenceSession(model_path, providers=["CPUExecutionProvider"]), labels


def preprocess(path: Path, size: int = 224) -> np.ndarray:
    from PIL import Image

    with Image.open(path) as im:
        x = np.asarray(im.convert("RGB").resize((size, size)), dtype=np.float32) / 255.0
    return ((x - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)


def interpret(damage_probs: np.ndarray, severity_probs: np.ndarray, labels: dict) -> dict:
    """Transforme les sorties brutes en conclusion d'agent (fonction pure, testee sans modele)."""
    types = labels["damage_types"]
    probs = {t: round(float(p), 3) for t, p in zip(types, damage_probs)}
    best = max(probs, key=probs.get)
    visible = probs[best] >= DAMAGE_THRESHOLD
    sev = labels["severity"][int(np.argmax(severity_probs))] if visible else None
    display = labels.get("display", {})
    top = sorted(probs, key=probs.get, reverse=True)[:3]
    return {
        "damage_visible": visible,
        "damage_type": best if visible else None,
        "damage_label": display.get(best, best) if visible else None,
        "damage_probabilities": probs,
        "top_damage": [{"type": t, "label": display.get(t, t), "p": probs[t]} for t in top],
        "severity": sev,
        "zones": [],  # VehiDE n'annote pas la zone du vehicule : non estimee (limite documentee)
        # VehiDE ne contient aucune photo intacte : "aucun type au-dessus de 0,5" signifie "modele incertain",
        # pas "vehicule intact". La confiance est donc toujours la probabilite du type le plus probable :
        # sous le seuil de l'agent image (0,55), le dossier part en revue humaine.
        "confidence": probs[best],
    }


def classify(path: Path, model_path: str | Path) -> dict:
    session, labels = _session(str(model_path))
    damage, severity = session.run(["damage", "severity"], {"image": preprocess(path, labels.get("input_size", 224))})
    return interpret(damage[0], severity[0], labels)
