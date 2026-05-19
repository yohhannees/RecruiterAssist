from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class RequirementType(StrEnum):
    EXPERIENCE_YEARS = "experience-years"
    TECHNICAL_SKILL = "technical-skill"
    DOMAIN_KNOWLEDGE = "domain-knowledge"
    SOFT_SKILL = "soft-skill"
    NICE_TO_HAVE = "nice-to-have"


class RequirementImportance(StrEnum):
    REQUIRED = "required"
    PREFERRED = "preferred"


class CoverageLabel(StrEnum):
    STRONG = "strong_evidence"
    WEAK = "weak_evidence"
    NONE = "no_evidence_found"
    CONTRADICTING = "contradicting_evidence"


class SourceType(StrEnum):
    TRANSCRIPT = "transcript"
    RESUME = "resume"
    CODE_SAMPLE = "code-sample"


class TranscriptLocator(BaseModel):
    source_type: Literal[SourceType.TRANSCRIPT] = SourceType.TRANSCRIPT
    turn_index: int
    speaker: str
    timestamp_start: str | None = None
    timestamp_end: str | None = None


class ResumeLocator(BaseModel):
    source_type: Literal[SourceType.RESUME] = SourceType.RESUME
    section: str
    page: int | None = None


class CodeLocator(BaseModel):
    source_type: Literal[SourceType.CODE_SAMPLE] = SourceType.CODE_SAMPLE
    file_path: str
    start_line: int
    end_line: int
    symbol: str | None = None


SourceLocator = Annotated[
    TranscriptLocator | ResumeLocator | CodeLocator,
    Field(discriminator="source_type"),
]


class Requirement(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    id: str
    jd_id: str | None = None
    text: str
    type: RequirementType
    importance: RequirementImportance
    normalized_query: str
    order_index: int
    details: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class JobDescription(BaseModel):
    id: str
    title: str
    raw_text: str
    company: str | None = None
    requirements: list[Requirement] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class EvidenceChunk(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    id: str
    candidate_id: str
    source_id: str
    source_type: SourceType
    text: str
    locator: SourceLocator | None = None
    start_char: int | None = None
    end_char: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SourceQuote(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    chunk_id: str
    quote: str
    locator: SourceLocator
    retrieval_score: float | None = None


class EvidenceCard(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    requirement_id: str
    coverage_label: CoverageLabel
    quotes: list[SourceQuote] = Field(default_factory=list)
    rationale: str
    model_name: str
    retrieval_notes: dict[str, Any] = Field(default_factory=dict)


class RequirementAnalysisResult(BaseModel):
    """One persisted analysis result per requirement, including missing evidence."""

    requirement_id: str
    evidence_card: EvidenceCard


class CandidateSource(Protocol):
    source_type: SourceType
    source_id: str

    def extract(self, candidate_id: str) -> list[EvidenceChunk]:
        ...
