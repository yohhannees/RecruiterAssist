from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from recruiterassist.config import get_settings
from recruiterassist.domain.schemas import (
    Requirement,
    RequirementImportance,
    RequirementType,
)
from recruiterassist.jd.prompts import JD_PARSE_SYSTEM_PROMPT


class ParsedRequirement(BaseModel):
    text: str
    type: RequirementType
    importance: RequirementImportance
    normalized_query: str
    details: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ParsedJD(BaseModel):
    title: str
    company: str | None = None
    requirements: list[ParsedRequirement]


@dataclass(frozen=True)
class Bullet:
    text: str
    importance: RequirementImportance


class JDParser:
    def __init__(self, *, use_llm: bool | None = None, model: str | None = None) -> None:
        self.use_llm = use_llm
        self.model = model or get_settings().anthropic_model

    def parse(self, jd_text: str, *, jd_id: str | None = None) -> ParsedJD:
        parsed = self._parse_with_llm_if_configured(jd_text) or self._parse_heuristic(jd_text)
        requirements = [
            parsed_requirement.model_dump()
            for parsed_requirement in parsed.requirements
        ]
        return ParsedJD(
            title=parsed.title,
            company=parsed.company,
            requirements=[
                ParsedRequirement(**requirement)
                for requirement in self._merge_near_duplicate_compounds(requirements)
            ],
        )

    def parse_requirements(self, jd_text: str, *, jd_id: str | None = None) -> list[Requirement]:
        parsed = self.parse(jd_text, jd_id=jd_id)
        return self.to_requirements(parsed, jd_id=jd_id)

    def to_requirements(self, parsed: ParsedJD, *, jd_id: str | None = None) -> list[Requirement]:
        return [
            Requirement(
                id=f"{jd_id}-req-{index:02d}" if jd_id else f"req-{index:02d}",
                jd_id=jd_id,
                text=requirement.text,
                type=requirement.type,
                importance=requirement.importance,
                normalized_query=requirement.normalized_query,
                order_index=index,
                details=requirement.details,
                metadata=requirement.metadata,
            )
            for index, requirement in enumerate(parsed.requirements, start=1)
        ]

    def _parse_with_llm_if_configured(self, jd_text: str) -> ParsedJD | None:
        if self.use_llm is False:
            return None
        if self.use_llm is None and not get_settings().llm_available:
            return None

        try:
            from langchain_anthropic import ChatAnthropic
            from langchain_core.messages import HumanMessage, SystemMessage
        except ImportError:
            if self.use_llm:
                raise
            return None

        if self.use_llm:
            get_settings().require_llm()

        llm = ChatAnthropic(model=self.model, temperature=0)
        response = llm.invoke(
            [
                SystemMessage(content=JD_PARSE_SYSTEM_PROMPT),
                HumanMessage(content=jd_text),
            ]
        )
        content = response.content
        if isinstance(content, list):
            content = "".join(str(part.get("text", part)) for part in content)

        try:
            payload = json.loads(str(content))
            return ParsedJD.model_validate(payload)
        except (json.JSONDecodeError, ValidationError):
            if self.use_llm:
                raise
            return None

    def _parse_heuristic(self, jd_text: str) -> ParsedJD:
        title = self._extract_title(jd_text)
        bullets = self._extract_bullets(jd_text)
        requirements = [self._parse_bullet(bullet) for bullet in bullets]
        return ParsedJD(title=title, requirements=requirements)

    def _extract_title(self, jd_text: str) -> str:
        for raw_line in jd_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            return re.sub(r"^#+\s*", "", line).strip()
        return "Untitled Job Description"

    def _extract_bullets(self, jd_text: str) -> list[Bullet]:
        bullets: list[Bullet] = []
        current_importance = RequirementImportance.REQUIRED
        current_text: list[str] = []

        def flush_current() -> None:
            nonlocal current_text
            if current_text:
                bullets.append(Bullet(text=" ".join(current_text).strip(), importance=current_importance))
                current_text = []

        for raw_line in jd_text.splitlines():
            line = raw_line.strip()
            if not line:
                flush_current()
                continue

            header = re.sub(r"^#+\s*", "", line).strip().lower()
            if "preferred" in header or "nice to have" in header or "bonus" in header:
                flush_current()
                current_importance = RequirementImportance.PREFERRED
                continue
            if "required" in header or "minimum" in header or "must have" in header:
                flush_current()
                current_importance = RequirementImportance.REQUIRED
                continue

            bullet_match = re.match(r"^(?:[-*]|\d+[.)])\s+(?P<text>.+)$", line)
            if bullet_match:
                flush_current()
                current_text = [bullet_match.group("text").strip()]
            elif current_text:
                current_text.append(line)

        flush_current()
        return bullets

    def _parse_bullet(self, bullet: Bullet) -> ParsedRequirement:
        text = self._clean_requirement_text(bullet.text)
        details = self._extract_details(text)
        requirement_type = self._classify_type(text, bullet.importance)
        normalized_text = self._normalized_requirement_text(text, requirement_type, details)

        return ParsedRequirement(
            text=normalized_text,
            type=requirement_type,
            importance=bullet.importance,
            normalized_query=self._build_normalized_query(normalized_text, details),
            details=details,
            metadata={"source_text": text} if text != normalized_text else {},
        )

    def _clean_requirement_text(self, text: str) -> str:
        cleaned = re.sub(r"\s+", " ", text).strip()
        return cleaned.rstrip(".")

    def _extract_details(self, text: str) -> list[str]:
        such_as_match = re.search(r"\bsuch as\s+(.+)$", text, flags=re.IGNORECASE)
        if not such_as_match:
            return []

        detail_text = re.sub(r"\.$", "", such_as_match.group(1).strip())
        parts = re.split(r",|\bor\b|\band\b", detail_text)
        details = [part.strip(" .;") for part in parts if part.strip(" .;")]
        return details

    def _classify_type(self, text: str, importance: RequirementImportance) -> RequirementType:
        lowered = text.lower()
        if re.search(r"\b\d+\+?\s*(?:years|yrs)\b", lowered):
            return RequirementType.EXPERIENCE_YEARS
        if any(term in lowered for term in ("communication", "explain", "stakeholder", "collaborat", "mentor")):
            return RequirementType.SOFT_SKILL
        if "nice-to-have" in lowered or "nice to have" in lowered or "bonus" in lowered:
            return RequirementType.NICE_TO_HAVE
        if any(term in lowered for term in ("defi", "ethereum", "evm", "protocol", "lending", "amm", "yield", "liquidation")):
            if any(term in lowered for term in ("foundry", "hardhat", "solidity", "rust", "typescript", "testing")):
                if "understanding" in lowered or "familiarity" in lowered or "prior work" in lowered:
                    return RequirementType.DOMAIN_KNOWLEDGE
                return RequirementType.TECHNICAL_SKILL
            return RequirementType.DOMAIN_KNOWLEDGE
        if any(term in lowered for term in ("solidity", "rust", "typescript", "foundry", "hardhat", "testing", "smart contract", "audit")):
            return RequirementType.TECHNICAL_SKILL
        if importance == RequirementImportance.PREFERRED:
            return RequirementType.NICE_TO_HAVE
        return RequirementType.TECHNICAL_SKILL

    def _normalized_requirement_text(
        self,
        text: str,
        requirement_type: RequirementType,
        details: list[str],
    ) -> str:
        lowered = text.lower()
        if details and "defi" in lowered and "protocol" in lowered:
            return "DeFi protocol familiarity"
        if requirement_type == RequirementType.EXPERIENCE_YEARS:
            match = re.search(
                r"(?P<years>\d+\+?\s*(?:years|yrs))\s+(?P<rest>.+?)(?:\s+experience)?$",
                text,
                flags=re.IGNORECASE,
            )
            if match:
                years = match.group("years")
                rest = match.group("rest")
                return f"{years} {rest} experience"
        return text

    def _build_normalized_query(self, text: str, details: list[str]) -> str:
        if details:
            return f"Evidence of {text}: {', '.join(details)}"
        return f"Evidence of {text}"

    def _merge_near_duplicate_compounds(self, requirements: list[dict[str, Any]]) -> list[dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        seen_compounds: dict[str, dict[str, Any]] = {}

        for requirement in requirements:
            details = requirement.get("details") or []
            key = ""
            text = str(requirement.get("text", "")).lower()
            if details and "defi" in text and "protocol" in text:
                key = "defi-protocol-familiarity"

            if key and key in seen_compounds:
                existing = seen_compounds[key]
                existing_details = list(existing.get("details") or [])
                for detail in details:
                    if detail not in existing_details:
                        existing_details.append(detail)
                existing["details"] = existing_details
                existing["normalized_query"] = self._build_normalized_query(
                    str(existing["text"]),
                    existing_details,
                )
                continue

            merged.append(requirement)
            if key:
                seen_compounds[key] = requirement

        return merged
