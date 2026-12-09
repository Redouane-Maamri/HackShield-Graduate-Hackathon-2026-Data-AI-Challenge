"""Schemas Pydantic partages par toute la chaine.

L'EvidenceStore suit contracts/evidence-store.schema.json (champs obligatoires
identiques). Les champs supplementaires (`errors`, `fraud.details`) sont
autorises par le schema JSON, qui n'interdit pas les proprietes additionnelles.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

SourceType = Literal["form", "image", "pdf", "audio", "contract"]


class ErrorCode(str, Enum):
    """Etats d'erreur minimaux exiges par ARCHITECTURE.md."""

    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


class PipelineError(BaseModel):
    code: ErrorCode
    stage: str
    message: str
    source_ref: str | None = None


# ---------------------------------------------------------------- entrees


class Incident(BaseModel):
    date: str | None = None
    type: str | None = None
    description: str | None = None
    location: str | None = None


class Attachment(BaseModel):
    path: str
    kind: Literal["image", "document", "unsupported"]


class Policy(BaseModel):
    policy_id: str
    product: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float = 0


class Claim(BaseModel):
    """Dossier normalise : les deux formats d'entree du kit aboutissent ici."""

    claim_id: str
    policy_id: str | None = None
    incident: Incident
    estimated_amount_eur: float | None = None
    attachments: list[Attachment] = Field(default_factory=list)
    declared_at: str | None = None
    base_dir: str = "."


class Clause(BaseModel):
    clause_id: str  # ex. "C-01"
    title: str
    text: str


# ---------------------------------------------------------------- EvidenceStore


class Evidence(BaseModel):
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: SourceType
    source_ref: str | None = None
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)


class FraudSignal(BaseModel):
    code: str
    weight: float = Field(ge=0, le=1)
    explanation: str
    evidence_ids: list[str] = Field(default_factory=list)


class Fraud(BaseModel):
    score: float = Field(ge=0, le=1)
    signals: list[str] = Field(default_factory=list)  # texte lisible (schema officiel)
    details: list[FraudSignal] = Field(default_factory=list)  # signal -> preuves


class Consistency(BaseModel):
    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: Fraud = Field(default_factory=lambda: Fraud(score=0))
    consistency: Consistency = Field(default_factory=lambda: Consistency(status="consistent"))
    errors: list[PipelineError] = Field(default_factory=list)

    @field_validator("evidences")
    @classmethod
    def unique_ids(cls, evidences: list[Evidence]) -> list[Evidence]:
        ids = [e.evidence_id for e in evidences]
        duplicates = {i for i in ids if ids.count(i) > 1}
        if duplicates:
            raise ValueError(f"evidence_id en double : {sorted(duplicates)}")
        return evidences

    def ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}

    def get(self, evidence_id: str) -> Evidence | None:
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def by_source(self, source_type: str) -> list[Evidence]:
        return [e for e in self.evidences if e.source_type == source_type]

    def find(self, **attrs: Any) -> list[Evidence]:
        """Preuves dont les attributs contiennent toutes les paires donnees."""
        return [e for e in self.evidences if all(e.attributes.get(k) == v for k, v in attrs.items())]

    def clause_ids(self) -> set[str]:
        return {e.attributes["clause_id"] for e in self.by_source("contract") if "clause_id" in e.attributes}


# ---------------------------------------------------------------- sortie


class TraceStep(BaseModel):
    """Execution d'un agent specialiste (pour la frise du pipeline dans la demo)."""

    stage: str
    target: str
    ms: float
    start_ms: float = 0
    evidences: int = 0
    status: Literal["ok", "warning", "error"] = "ok"


class RuleStep(BaseModel):
    """Une regle de l'arbitre, evaluee dans l'ordre : declenchee ou non, et pourquoi."""

    rule: int
    label: str
    triggered: bool
    detail: str = ""


class Decision(BaseModel):
    claim_id: str
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: float
    fraud_risk: Literal["low", "medium", "high", "unknown"]
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str
    errors: list[PipelineError] = Field(default_factory=list)
    rule_path: list[RuleStep] = Field(default_factory=list)  # regles de l'arbitre evaluees, dans l'ordre
    confidence_breakdown: dict[str, float] = Field(default_factory=dict)
    timings_ms: dict[str, float] = Field(default_factory=dict)
    trace: list[TraceStep] = Field(default_factory=list)
