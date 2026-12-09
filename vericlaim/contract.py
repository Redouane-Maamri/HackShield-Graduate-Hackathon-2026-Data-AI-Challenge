"""Raisonneur contrat : retrouve les clauses pertinentes et les depose dans
l'EvidenceStore sous forme de preuves `contract` (ev-contract-c-01, ...).

Recherche : TF-IDF + similarite cosinus sur le texte des clauses. Les requetes
sont construites a partir de la situation decrite dans l'EvidenceStore (type de
sinistre, pieces manquantes, contradictions). Sur 5 clauses c'est simple, mais le
meme mecanisme fonctionne sur un contrat de 200 clauses sans changer l'arbitre.

L'arbitre ne voit le contrat qu'a travers ces preuves : s'il a besoin d'une
clause qui n'a pas ete retrouvee, sa citation est rejetee (citation_invalid).
"""

from __future__ import annotations

import re
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from vericlaim.models import Clause, Evidence, EvidenceStore

CLAUSE_RE = re.compile(r"^##\s*Clause\s+(C-\d+)\s*[-–]\s*(.+?)\s*$", re.MULTILINE)
MIN_SCORE = 0.08  # en dessous, une clause n'est pas consideree comme pertinente


def load_clauses(path: str | Path) -> list[Clause]:
    text = Path(path).read_text(encoding="utf-8")
    matches = list(CLAUSE_RE.finditer(text))
    clauses = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end():end].strip().replace("`", "")
        clauses.append(Clause(clause_id=m.group(1), title=m.group(2), text=body))
    return clauses


class ClauseRetriever:
    def __init__(self, clauses: list[Clause]):
        self.clauses = clauses
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
        self.matrix = self.vectorizer.fit_transform(f"{c.title}. {c.text}" for c in clauses)

    def search(self, query: str, k: int = 1) -> list[tuple[Clause, float]]:
        return self.search_many([query], k)[0]

    def search_many(self, queries: list[str], k: int = 1) -> list[list[tuple[Clause, float]]]:
        """Toutes les requetes en un seul appel (une transformation TF-IDF au lieu de n)."""
        out = []
        for scores in cosine_similarity(self.vectorizer.transform(queries), self.matrix):
            ranked = sorted(zip(self.clauses, scores), key=lambda x: -x[1])
            out.append([(c, float(s)) for c, s in ranked[:k] if s >= MIN_SCORE])
        return out


def build_queries(store: EvidenceStore, missing: list[str], issue_codes: list[str]) -> list[str]:
    """Une requete par question que l'arbitre devra trancher."""
    types = [e.attributes["incident_type"] for e in store.find(field="incident_type")]
    incident_type = (types[0] if types else "incident").replace("_", " ")
    queries = [
        "collision damage covered incident between policy effective dates consistent with declared event",
        f"{incident_type} excluded without an insured collision",
        "deductible subtracted from the eligible repair amount when a covered claim is accepted",
    ]
    # C-03 (preuves) : piece manquante, piece en erreur, ou aucun montant etabli par une piece (ex. vol sans devis).
    if missing or store.errors or not store.find(field="estimate_amount"):
        queries.append("claimant must provide description and reasonable evidence of the damage missing evidence human review")
    if issue_codes:
        queries.append("material contradictions between declared date damage description repair estimate require fraud review")
    return queries


def add_clause_evidence(store: EvidenceStore, retriever: ClauseRetriever, queries: list[str]) -> None:
    best: dict[str, tuple[Clause, float, str]] = {}
    for q, hits in zip(queries, retriever.search_many(queries, k=1)):
        for clause, score in hits:
            if clause.clause_id not in best or score > best[clause.clause_id][1]:
                best[clause.clause_id] = (clause, score, q)
    for clause, score, q in sorted(best.values(), key=lambda x: x[0].clause_id):
        store.evidences.append(Evidence(
            evidence_id=f"ev-contract-{clause.clause_id.lower()}",
            source_type="contract",
            source_ref=f"auto-policy-synthetic.md#{clause.clause_id}",
            claim=f"{clause.clause_id} - {clause.title} : {clause.text}",
            confidence=round(min(1.0, 0.5 + score), 3),
            attributes={"clause_id": clause.clause_id, "retrieval_score": round(score, 3), "query": q},
        ))
