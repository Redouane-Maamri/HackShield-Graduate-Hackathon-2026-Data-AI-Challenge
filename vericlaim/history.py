"""Historique des sinistres deja traites : detecte une photo reutilisee.

Une photo deja presentee dans un dossier anterieur (meme fichier, ou meme image
reencodee / redimensionnee) est un indice classique de fraude. Deux empreintes :

- `sha256` du contenu : copie exacte (tous formats, SVG compris) ;
- `ahash` (empreinte perceptuelle 8x8, 64 bits) pour les photos raster : resiste
  a la recompression et au redimensionnement ; distance de Hamming <= 6 = meme image.

L'agent ne compare que des empreintes ; le resultat devient une preuve `image`
(champ `image_reused`) dans l'EvidenceStore. L'arbitre ne voit jamais l'historique.
Un indice n'est pas une preuve : il envoie en revue fraude (clause C-04).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from vericlaim.agents.image_agent import fingerprints
from vericlaim.models import Evidence, EvidenceStore

AHASH_MAX_DISTANCE = 6


@dataclass
class HistoryIndex:
    """Empreintes des photos des dossiers anterieurs : (claim_id, fichier, sha256, ahash)."""

    entries: list[tuple[str, str, str, str | None]] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path | None) -> "HistoryIndex":
        index = cls()
        if not path or not Path(path).is_file():
            return index
        base = Path(path).parent
        for item in json.loads(Path(path).read_text("utf-8")):
            for photo in item.get("photos", []):
                p = base / photo
                if p.is_file():
                    fp = fingerprints(p)
                    index.entries.append((item["claim_id"], photo, fp["sha256"], fp.get("ahash")))
        return index

    def match(self, sha256: str | None, ahash: str | None) -> tuple[str, str, str] | None:
        for claim_id, photo, h, a in self.entries:
            if sha256 and sha256 == h:
                return claim_id, photo, "copie exacte (sha256)"
            if ahash and a and hamming(ahash, a) <= AHASH_MAX_DISTANCE:
                return claim_id, photo, f"image quasi identique (ahash, distance {hamming(ahash, a)})"
        return None


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def check(store: EvidenceStore, index: HistoryIndex) -> list[Evidence]:
    found = []
    if not index.entries:
        return found
    for img in store.find(field="image_damage") + store.find(field="image_checks"):
        hit = index.match(img.attributes.get("sha256"), img.attributes.get("ahash"))
        if hit:
            claim_id, photo, how = hit
            found.append(Evidence(
                evidence_id=f"{img.evidence_id}-reused", source_type="image", source_ref=img.source_ref,
                claim=f"La photo {img.source_ref} a deja ete presentee dans le dossier {claim_id} ({how}).",
                confidence=0.99 if "sha256" in how else 0.85,
                attributes={"field": "image_reused", "previous_claim": claim_id, "previous_photo": photo,
                            "method": how, "image_evidence": img.evidence_id}))
    return found
