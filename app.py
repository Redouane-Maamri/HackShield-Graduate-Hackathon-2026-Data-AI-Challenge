"""Demonstration VeriClaim - lancer avec :  streamlit run app.py

Parcours de soutenance (SUBMISSION.md) :
1. dossier entrant  2. sorties des specialistes  3. EvidenceStore et identifiants
4. decision, citations, score de fraude  5. cas degrade (barre laterale)
"""

from __future__ import annotations

import base64
import copy
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from vericlaim.arbiter import invalid_citations
from vericlaim.contract import ClauseRetriever, load_clauses
from vericlaim.intake import load_policies
from vericlaim.letter import draft_letter
from vericlaim.pipeline import process_claim

ROOT = Path(__file__).resolve().parent
SYN = ROOT / "data" / "synthetic-dataset"
SAMPLE = ROOT / "data" / "sample-claim"
HOLDOUT = ROOT / "data" / "eval-holdout"

DECISION_STYLE = {
    "covered": ("Couvert", "#1e7b45"),
    "not_covered": ("Non couvert", "#a33a3a"),
    "undetermined": ("Non determine", "#9a6a00"),
}
ROUTE_LABEL = {"automatic": "Decision automatique", "human_review": "Revue humaine", "fraud_review": "Revue fraude"}

st.set_page_config(page_title="VeriClaim - ATLASMIND", layout="wide")


@st.cache_resource
def engine():
    return load_policies(SYN / "policies.json"), ClauseRetriever(load_clauses(SYN / "contracts" / "auto-policy-synthetic.md"))


def load_cases() -> dict[str, tuple[dict, Path]]:
    cases = {c["claim_id"]: (c, SYN) for c in json.loads((SYN / "claims.json").read_text("utf-8"))}
    sample = json.loads((SAMPLE / "claim.json").read_text("utf-8"))
    cases[sample["claim_id"] + " (dossier demo)"] = (sample, SAMPLE)
    if (HOLDOUT / "claims.json").exists():
        for c in json.loads((HOLDOUT / "claims.json").read_text("utf-8")):
            cases[c["claim_id"] + " (jeu cache)"] = (c, HOLDOUT)
    return cases


def attachment_paths(raw: dict) -> list[str]:
    return [a["path"] if isinstance(a, dict) else a for a in raw.get("attachments", [])]


def show_attachment(path: Path) -> None:
    if not path.exists():
        st.error(f"Fichier introuvable : {path.name}")
    elif path.suffix.lower() == ".svg":
        b64 = base64.b64encode(path.read_bytes()).decode()
        st.markdown(f'<img src="data:image/svg+xml;base64,{b64}" style="width:100%;border-radius:6px">',
                    unsafe_allow_html=True)
    elif path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        st.image(str(path))
    else:
        st.code(path.read_text("utf-8", errors="replace")[:1500], language=None)


# ------------------------------------------------------------------ barre laterale
policies, retriever = engine()
cases = load_cases()

st.sidebar.title("VeriClaim")
st.sidebar.caption("Equipe ATLASMIND - HackShield 2026")
choice = st.sidebar.selectbox("Dossier", list(cases))
raw_original, base_dir = cases[choice]
raw = copy.deepcopy(raw_original)

uploaded = st.sidebar.file_uploader("...ou charger un dossier JSON", type="json")
if uploaded:
    raw, base_dir = json.loads(uploaded.read()), SYN
    raw = raw[0] if isinstance(raw, list) else raw

st.sidebar.markdown("### Cas degrade")
st.sidebar.caption("Modifier le dossier pour voir la reaction du systeme.")
docs = attachment_paths(raw)
removed = st.sidebar.multiselect("Retirer une piece", docs)
incident = raw.setdefault("incident", {})
new_date = st.sidebar.text_input("Date du sinistre", incident.get("date", ""))
amount_key = "estimated_amount_eur" if "estimated_amount_eur" in raw else None
amount_now = raw.get("estimated_amount_eur", incident.get("estimated_amount_eur", 0)) or 0
new_amount = st.sidebar.number_input("Montant declare (EUR)", value=float(amount_now), step=100.0)

if removed:
    raw["attachments"] = [a for a in raw.get("attachments", [])
                          if (a["path"] if isinstance(a, dict) else a) not in removed]
incident["date"] = new_date or None
if amount_key:
    raw["estimated_amount_eur"] = new_amount
else:
    incident["estimated_amount_eur"] = new_amount
modified = raw != raw_original and not uploaded
if modified:
    st.sidebar.warning("Dossier modifie (cas degrade)")

# ------------------------------------------------------------------ traitement
store, decision = process_claim(raw, base_dir, policies, retriever)

label, color = DECISION_STYLE[decision.decision]
st.markdown(
    f"<div style='padding:14px 18px;border-radius:10px;background:{color};color:white'>"
    f"<span style='font-size:13px;opacity:.85'>{decision.claim_id}</span><br>"
    f"<span style='font-size:28px;font-weight:700'>{label}</span>"
    f"<span style='font-size:18px;margin-left:14px'>{ROUTE_LABEL[decision.route]}</span></div>",
    unsafe_allow_html=True)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Score de fraude", f"{decision.fraud_score:.2f}", decision.fraud_risk, delta_color="off")
c2.metric("Montant eligible", f"{decision.eligible_amount_eur:g} EUR" if decision.eligible_amount_eur is not None else "-")
c3.metric("Confiance", f"{decision.confidence:.2f}")
c4.metric("Temps de traitement", f"{decision.timings_ms.get('total', 0):.1f} ms")
st.info(decision.explanation)

tabs = st.tabs(["1. Dossier entrant", "2. Preuves (EvidenceStore)", "3. Coherence et fraude",
                "4. Decision et citations", "5. Lettre au client", "6. Erreurs", "Evaluation"])

with tabs[0]:
    left, right = st.columns([1, 2])
    with left:
        st.subheader("Formulaire")
        st.json({k: v for k, v in raw.items() if k != "attachments"})
    with right:
        st.subheader("Pieces jointes")
        paths = attachment_paths(raw)
        if not paths:
            st.warning("Aucune piece jointe.")
        cols = st.columns(max(1, min(3, len(paths))))
        for i, p in enumerate(paths):
            with cols[i % len(cols)]:
                st.caption(Path(p).name)
                show_attachment(base_dir / p)

with tabs[1]:
    if store is None:
        st.error("Dossier invalide : aucun EvidenceStore produit.")
    else:
        st.caption("Chaque conclusion d'un agent devient une preuve avec un identifiant. "
                   "L'arbitre ne lit que ce tableau, jamais les pieces brutes.")
        cited = set(decision.citations)
        st.dataframe(pd.DataFrame([{
            "citee": "oui" if e.evidence_id in cited else "",
            "evidence_id": e.evidence_id, "source": e.source_type, "preuve": e.claim,
            "confiance": e.confidence, "reference": e.source_ref,
        } for e in store.evidences]), width="stretch", hide_index=True)
        with st.expander("EvidenceStore complet (JSON, conforme a contracts/evidence-store.schema.json)"):
            st.json(json.loads(store.model_dump_json()))

with tabs[2]:
    if store:
        st.subheader(f"Coherence : {store.consistency.status}")
        for issue in store.consistency.issues or ["Aucune contradiction detectee."]:
            st.write("- " + issue)
        st.subheader(f"Score de fraude : {store.fraud.score:.2f}")
        st.progress(min(1.0, store.fraud.score))
        st.caption("Formule : score = 1 - produit(1 - poids). Seuils : < 0.3 faible, 0.3-0.6 moyen, >= 0.6 eleve. "
                   "Revue fraude a partir de 0.5. Un signal n'est jamais une preuve de fraude (clause C-04).")
        if store.fraud.details:
            st.dataframe(pd.DataFrame([{"signal": s.code, "poids": s.weight, "explication": s.explanation,
                                        "preuves": ", ".join(s.evidence_ids)} for s in store.fraud.details]),
                         width="stretch", hide_index=True)
        for line in store.fraud.signals:
            if "ramene a 0" in line or line.startswith("Aucun"):
                st.caption(line)

with tabs[3]:
    st.subheader("Citations")
    bad = set(invalid_citations(decision, store)) if store else set()
    for c in decision.citations:
        ev = store.get(c) if store and c.startswith("ev-") else None
        if c.startswith("C-") and store:
            ev = store.get(f"ev-contract-{c.lower()}")
        status = "INVALIDE" if c in bad else "verifiee"
        st.write(f"**{c}** ({status}) - {ev.claim if ev else ''}")
    st.subheader("Sortie JSON")
    st.json(json.loads(decision.model_dump_json()))

with tabs[4]:
    st.caption("Brouillon genere a partir de la decision, a valider par un gestionnaire.")
    st.text(draft_letter(decision))

with tabs[5]:
    if decision.errors:
        st.dataframe(pd.DataFrame([{"code": e.code.value, "etape": e.stage, "message": e.message,
                                    "piece": e.source_ref} for e in decision.errors]),
                     width="stretch", hide_index=True)
    else:
        st.success("Aucune erreur.")

with tabs[6]:
    for name in ["metrics-synthetic-dataset.md", "metrics-eval-holdout.md"]:
        path = ROOT / "results" / name
        if path.exists():
            st.markdown(path.read_text("utf-8"))
