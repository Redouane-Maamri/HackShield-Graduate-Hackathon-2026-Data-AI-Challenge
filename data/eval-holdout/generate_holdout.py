"""Generates data/eval-holdout/ (claims, policies, expected results, extra photos, one PDF estimate).
Expected answers are decided from the contract clauses C-01..C-05 only."""
import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
DOCS = OUT / "docs"
DOCS.mkdir(parents=True, exist_ok=True)

SVG_REAR = """<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="700" viewBox="0 0 1200 700" role="img" aria-labelledby="title desc">
  <title id="title">Illustration synthetique d'un dommage arriere</title>
  <desc id="desc">Vehicule vu de l'arriere avec une zone rouge sur le pare-chocs arriere.</desc>
  <rect width="1200" height="700" fill="#f3f0e9"/>
  <rect y="540" width="1200" height="160" fill="#d9d0be"/>
  <path d="M245 470 L300 250 Q320 195 385 175 L815 175 Q880 195 900 250 L955 470 Z" fill="#fbfaf7" stroke="#4b4033" stroke-width="12"/>
  <path d="M345 225 Q600 160 855 225 L830 345 L370 345 Z" fill="#c4d2d3" stroke="#4b4033" stroke-width="9"/>
  <rect x="350" y="365" width="500" height="85" rx="18" fill="#c8a878" stroke="#4b4033" stroke-width="9"/>
  <path d="M520 370 L760 370 L760 450 L520 450 Z" fill="#dc4b4b" fill-opacity=".72" stroke="#a82222" stroke-width="10" stroke-dasharray="18 12"/>
  <text x="55" y="80" font-family="sans-serif" font-size="34" font-weight="700" fill="#4b4033">DONNEE SYNTHETIQUE - DOMMAGE ARRIERE</text>
  <text x="55" y="125" font-family="sans-serif" font-size="24" fill="#6b5b49">Zone a analyser : pare-chocs arriere</text>
</svg>"""

SVG_FRONT = """<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="700" viewBox="0 0 1200 700" role="img" aria-labelledby="title desc">
  <title id="title">Illustration synthetique d'un dommage avant</title>
  <desc id="desc">Vehicule vu de face avec une zone rouge sur le pare-chocs avant.</desc>
  <rect width="1200" height="700" fill="#edf4f1"/>
  <rect y="540" width="1200" height="160" fill="#c8d8d1"/>
  <path d="M250 470 L305 260 Q330 205 390 180 L810 180 Q870 205 895 260 L950 470 Z" fill="#f9fbfa" stroke="#29443d" stroke-width="12"/>
  <path d="M375 225 Q600 150 825 225 L780 350 L420 350 Z" fill="#a9ccd1" stroke="#29443d" stroke-width="9"/>
  <path d="M270 430 Q600 490 930 430 L950 505 Q600 570 250 505 Z" fill="#8eb2a7" stroke="#29443d" stroke-width="10"/>
  <path d="M330 440 L700 470 L700 530 L330 505 Z" fill="#dc4b4b" fill-opacity=".72" stroke="#a82222" stroke-width="10" stroke-dasharray="18 12"/>
  <text x="55" y="80" font-family="sans-serif" font-size="34" font-weight="700" fill="#29443d">DONNEE SYNTHETIQUE - DOMMAGE AVANT</text>
  <text x="55" y="125" font-family="sans-serif" font-size="24" fill="#42635b">Zone a analyser : pare-chocs avant</text>
</svg>"""

(DOCS / "photo-rear-damage.svg").write_text(SVG_REAR, "utf-8")
(DOCS / "photo-front-damage.svg").write_text(SVG_FRONT, "utf-8")
# HO-012 : the same file as a photo already paid in an earlier claim (see history.json)
left = (OUT.parent / "sample-claim" / "damage-left-side.svg").read_text("utf-8")
reused = left.replace("Zone a analyser : portiere avant gauche", "Zone a analyser : portiere avant gauche (photo HO)")
(DOCS / "photo-door-ho012.svg").write_text(reused, "utf-8")
(DOCS / "archive-clm-2025-118-door.svg").write_text(reused, "utf-8")


def minimal_pdf(lines: list[str]) -> bytes:
    """A real, valid one-page PDF with a text layer (no external library)."""
    content = "BT /F1 12 Tf 60 780 Td 16 TL\n" + "".join(
        f"({l.replace('(', '[').replace(')', ']')}) Tj T*\n" for l in lines) + "ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


(DOCS / "est-ho-021.pdf").write_bytes(minimal_pdf([
    "DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION",
    "Reference: DEV-H021",
    "Vehicule: modele fictif VC-31",
    "Zone: pare-chocs arriere",
    "Montant total TTC: 1 960,00 EUR",
    "Date du devis: 2026-10-14",
]))

policies = [
    {"policy_id": "POL-SYN-AUTO-001", "product": "auto-premium", "effective_from": "2026-01-01",
     "effective_to": "2026-12-31", "coverage": ["collision_damage", "theft", "glass"], "deductible_eur": 300},
    {"policy_id": "POL-SYN-AUTO-002", "product": "auto-premium", "effective_from": "2026-01-01",
     "effective_to": "2026-12-31", "coverage": ["collision_damage", "theft", "glass"], "deductible_eur": 500},
    {"policy_id": "POL-SYN-AUTO-003", "product": "auto-standard", "effective_from": "2026-06-01",
     "effective_to": "2026-12-31", "coverage": ["collision_damage"], "deductible_eur": 750},
    {"policy_id": "POL-SYN-AUTO-004", "product": "auto-basic", "effective_from": "2026-01-01",
     "effective_to": "2026-12-31", "coverage": ["third_party_liability"], "deductible_eur": 0},
    {"policy_id": "POL-HO-AUTO-005", "product": "auto-standard", "effective_from": "2026-03-01",
     "effective_to": "2026-09-30", "coverage": ["collision_damage"], "deductible_eur": 350},
    {"policy_id": "POL-HO-AUTO-006", "product": "auto-premium", "effective_from": "2026-02-15",
     "effective_to": "2027-02-14", "coverage": ["collision_damage", "glass"], "deductible_eur": 400},
]

L, F, R = "../sample-claim/damage-left-side.svg", "docs/photo-front-damage.svg", "docs/photo-rear-damage.svg"
F_INTACT = "../sample-claim/damage-front-bumper.svg"


def claim(cid, pol, date, typ, desc, amount, att, declared=None):
    c = {"claim_id": cid, "policy_id": pol, "incident": {"date": date, "type": typ, "description": desc},
         "estimated_amount_eur": amount, "attachments": att, "reported_by": "policyholder"}
    if declared:
        c["declared_at"] = declared
    return c


def exp(cid, dec, route, risk, cites, scenario, eligible=None):
    e = {"claim_id": cid, "coverage_decision": dec, "route": route, "fraud_risk": risk,
         "required_citations": cites, "scenario": scenario}
    if eligible is not None:
        e["eligible_amount_eur"] = eligible
    return e


rows = [
    (claim("CLM-HO-001", "POL-SYN-AUTO-001", "2026-09-02", "collision", "Scraped the front left door against a pillar in an underground car park.", 1420, [L, "docs/est-ho-001.txt"]),
     exp("CLM-HO-001", "covered", "automatic", "low", ["C-01", "C-05"], "clean collision", 1120)),
    (claim("CLM-HO-002", "POL-SYN-AUTO-002", "2026-10-05", "collision", "Another vehicle hit the left side, front door and wing, at a roundabout.", 2340, [L, "docs/est-ho-002.txt"]),
     exp("CLM-HO-002", "covered", "automatic", "low", ["C-01", "C-05"], "clean collision, European amount format", 1840)),
    (claim("CLM-HO-003", "POL-HO-AUTO-006", "2026-08-11", "collision", "Rear bumper hit while reversing out of a parking space.", 1800, [R, "docs/est-ho-003.txt"]),
     exp("CLM-HO-003", "covered", "automatic", "low", ["C-01", "C-05"], "clean collision, estimate with HT/TVA/TTC lines", 1400)),
    (claim("CLM-HO-004", "POL-SYN-AUTO-003", "2026-07-14", "collision", "Front bumper and bonnet damaged in a low-speed front collision.", 3050, [F, "docs/est-ho-004.txt"]),
     exp("CLM-HO-004", "covered", "automatic", "low", ["C-01", "C-05"], "clean front collision, new photo", 2300)),
    (claim("CLM-HO-005", "POL-SYN-AUTO-001", "2026-11-03", "collision", "Front left door dented by a car door in a supermarket car park.", 2000, [L, "docs/est-ho-005.txt"]),
     exp("CLM-HO-005", "covered", "automatic", "low", ["C-01", "C-05"], "tricky: estimate 7.5% above declared amount, still acceptable", 1850)),
    (claim("CLM-HO-006", "POL-SYN-AUTO-002", "2026-10-18", "collision", "Left side scraped against a wall.", 1600, [L]),
     exp("CLM-HO-006", "undetermined", "human_review", "unknown", ["C-03"], "missing repair estimate")),
    (claim("CLM-HO-007", "POL-SYN-AUTO-001", "2026-10-19", "collision", "Rear bumper hit at a traffic light.", 1240, ["docs/est-ho-007.txt"]),
     exp("CLM-HO-007", "undetermined", "human_review", "unknown", ["C-03"], "missing damage photo")),
    (claim("CLM-HO-008", "POL-SYN-AUTO-002", "2026-11-12", "collision", "Collision on the motorway, documents to follow.", 3500, []),
     exp("CLM-HO-008", "undetermined", "human_review", "unknown", ["C-03"], "no attachment at all")),
    (claim("CLM-HO-009", "POL-SYN-AUTO-001", "2026-10-09", "collision", "Front left door hit in a parking lot.", 1980, [L, "docs/est-ho-009.txt"]),
     exp("CLM-HO-009", "undetermined", "fraud_review", "medium", ["C-01", "C-04"], "estimate dated 7 days BEFORE the incident")),
    (claim("CLM-HO-010", "POL-SYN-AUTO-002", "2026-11-08", "collision", "Light scratch on the left front door.", 2100, [L, "docs/est-ho-010.txt"]),
     exp("CLM-HO-010", "undetermined", "fraud_review", "high", ["C-01", "C-04"], "estimate 3.8x the declared amount, light damage described")),
    (claim("CLM-HO-011", "POL-SYN-AUTO-001", "2026-09-21", "collision", "Rear-end impact while stopped at a red light.", 2600, [L, "docs/est-ho-011.txt"]),
     exp("CLM-HO-011", "undetermined", "fraud_review", "medium", ["C-01", "C-04"], "photo shows left door damage, declaration and estimate say rear")),
    (claim("CLM-HO-012", "POL-SYN-AUTO-002", "2026-11-14", "collision", "Front left door hit by a cyclist.", 1650, ["docs/photo-door-ho012.svg", "docs/est-ho-012.txt"]),
     exp("CLM-HO-012", "undetermined", "fraud_review", "medium", ["C-01", "C-04"], "photo identical to one already paid in claim CLM-2025-118 (history)")),
    (claim("CLM-HO-013", "POL-SYN-AUTO-001", "2026-10-28", "mechanical_failure", "Turbocharger failure on the motorway, no collision.", 2780, ["docs/est-ho-013.txt"]),
     exp("CLM-HO-013", "not_covered", "automatic", "low", ["C-02"], "mechanical failure exclusion")),
    (claim("CLM-HO-014", "POL-SYN-AUTO-003", "2026-09-08", "glass", "Windscreen cracked by a stone thrown up by a truck.", 690, ["docs/est-ho-014.txt"]),
     exp("CLM-HO-014", "not_covered", "automatic", "low", [], "glass damage, policy covers collision only")),
    (claim("CLM-HO-015", "POL-SYN-AUTO-004", "2026-10-30", "theft", "Vehicle stolen overnight from the street.", 9000, []),
     exp("CLM-HO-015", "not_covered", "automatic", "low", [], "theft, policy covers third-party liability only")),
    (claim("CLM-HO-016", "POL-SYN-AUTO-003", "2026-04-10", "collision", "Front left door hit in a car park.", 1500, [L, "docs/est-ho-016.txt"]),
     exp("CLM-HO-016", "not_covered", "automatic", "low", ["C-01"], "incident before policy start (2026-06-01)")),
    (claim("CLM-HO-017", "POL-HO-AUTO-005", "2026-10-22", "collision", "Rear bumper hit while parked.", 1320, [R, "docs/est-ho-017.txt"]),
     exp("CLM-HO-017", "not_covered", "automatic", "low", ["C-01"], "incident after policy end (2026-09-30)")),
    (claim("CLM-HO-018", "POL-SYN-AUTO-001", "2026-10-11", "collision", "Front left door scraped.", 1400, [L, "docs/est-ho-018.txt"]),
     exp("CLM-HO-018", "undetermined", "human_review", "unknown", ["C-03"], "unreadable estimate file")),
    (claim("CLM-HO-019", "POL-SYN-AUTO-002", "2026-11-02", "collision", "Front left door scraped in a narrow street.", 1300, [L, "docs/est-ho-019.docx"]),
     exp("CLM-HO-019", "undetermined", "human_review", "unknown", ["C-03"], "unsupported estimate format (.docx)")),
    (claim("CLM-HO-020", "POL-SYN-AUTO-001", "2026-08-28", "collision", "Front bumper hit a bollard while parking.", 1100, [F, "docs/est-ho-020.txt"], declared="2026-11-20T10:00:00Z"),
     exp("CLM-HO-020", "covered", "automatic", "low", ["C-01", "C-05"], "late declaration (84 days) - the contract sets no deadline", 800)),
    (claim("CLM-HO-021", "POL-HO-AUTO-006", "2026-10-13", "collision", "Rear bumper damaged by a delivery van reversing.", 1960, [R, "docs/est-ho-021.pdf"]),
     exp("CLM-HO-021", "covered", "automatic", "low", ["C-01", "C-05"], "clean collision, real PDF estimate", 1560)),
    (claim("CLM-HO-022", "POL-SYN-AUTO-002", "2026-11-19", "collision", "Rear bumper hit in a traffic jam.", 1500, [R, "docs/est-ho-022.txt"]),
     exp("CLM-HO-022", "undetermined", "human_review", "medium", ["C-01"], "borderline: estimate 15% above declared amount - doubtful, needs a human")),
]

(OUT / "claims.json").write_text(json.dumps([r[0] for r in rows], indent=2, ensure_ascii=False) + "\n", "utf-8")
(OUT / "expected-results.json").write_text(json.dumps([r[1] for r in rows], indent=2, ensure_ascii=False) + "\n", "utf-8")
(OUT / "policies.json").write_text(json.dumps(policies, indent=2) + "\n", "utf-8")
(OUT / "history.json").write_text(json.dumps([
    {"claim_id": "CLM-2025-118", "status": "paid", "paid_on": "2025-12-02",
     "photos": ["docs/archive-clm-2025-118-door.svg"]},
], indent=2) + "\n", "utf-8")
print(len(rows), "claims")
