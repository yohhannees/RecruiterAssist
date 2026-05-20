from __future__ import annotations

import json
from typing import Any

import anthropic

from recruiterassist.config import get_settings
from recruiterassist.domain.schemas import (
    CoverageLabel,
    EvidenceCard,
    EvidenceChunk,
    Requirement,
    SourceQuote,
    TranscriptLocator,
)

_SYSTEM_PROMPT = """You are a hiring evidence analyst. Given candidate interview transcript evidence and a list of job requirements, assess each requirement's coverage.

Return ONLY valid JSON with this exact structure:
{
  "analyses": [
    {
      "requirement_id": "<id from the requirements list>",
      "coverage_label": "strong_evidence | weak_evidence | no_evidence_found | contradicting_evidence",
      "rationale": "<1-2 sentences explaining your assessment>",
      "quotes": [
        {"text": "<verbatim or near-verbatim quote from the transcript>", "turn_index": <integer>}
      ]
    }
  ]
}

Definitions:
- strong_evidence: candidate demonstrates the requirement with specific examples, depth, or named tools/protocols
- weak_evidence: candidate mentions the topic but without specifics, depth, or concrete examples
- no_evidence_found: the topic does not appear meaningfully in the evidence
- contradicting_evidence: candidate explicitly lacks the skill or states something that contradicts the requirement

Include every requirement_id from the input, even those with no_evidence_found.
Only include quotes that are grounded verbatim in the evidence. No fabricated quotes.
"""


class EvidenceAnalyzer:
    def __init__(self, model: str | None = None) -> None:
        self.model = model or get_settings().anthropic_model

    def analyze(
        self,
        requirements: list[Requirement],
        chunks: list[EvidenceChunk],
        candidate_id: str,
    ) -> list[EvidenceCard]:
        get_settings().require_llm()

        if not requirements or not chunks:
            return []

        evidence_text = self._build_evidence_text(chunks)
        requirements_text = self._build_requirements_text(requirements)

        try:
            payload = self._call_llm(requirements_text, evidence_text)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Claude returned non-JSON: {exc}") from exc
        except anthropic.APIError as exc:
            raise RuntimeError(f"Anthropic API error: {exc}") from exc

        return self._parse_response(payload, requirements, chunks)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_evidence_text(self, chunks: list[EvidenceChunk]) -> str:
        lines: list[str] = []
        for chunk in chunks:
            locator = chunk.locator
            if isinstance(locator, TranscriptLocator):
                ts = f" [{locator.timestamp_start}]" if locator.timestamp_start else ""
                prefix = f"[Turn {locator.turn_index}{ts}] {locator.speaker}:"
            else:
                prefix = f"[{chunk.source_id}]"
            lines.append(f"{prefix} {chunk.text}")
        return "\n\n".join(lines)

    def _build_requirements_text(self, requirements: list[Requirement]) -> str:
        lines: list[str] = []
        for req in requirements:
            detail_str = f" (e.g. {', '.join(req.details)})" if req.details else ""
            lines.append(
                f'id={req.id!r} | {req.type} | {req.importance} | "{req.text}"{detail_str}'
            )
        return "\n".join(lines)

    def _call_llm(self, requirements_text: str, evidence_text: str) -> dict[str, Any]:
        settings = get_settings()
        client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        user_message = (
            f"## Job Requirements\n{requirements_text}\n\n"
            f"## Candidate Evidence\n{evidence_text}"
        )
        response = client.messages.create(
            model=self.model,
            max_tokens=4096,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )
        content = str(response.content[0].text).strip()
        if content.startswith("```"):
            _, _, rest = content.partition("\n")
            content = rest.rstrip("` \n")
        return json.loads(content)

    def _parse_response(
        self,
        payload: dict[str, Any],
        requirements: list[Requirement],
        chunks: list[EvidenceChunk],
    ) -> list[EvidenceCard]:
        req_map = {req.id: req for req in requirements}

        chunks_by_turn: dict[int, list[EvidenceChunk]] = {}
        for chunk in chunks:
            if isinstance(chunk.locator, TranscriptLocator):
                chunks_by_turn.setdefault(chunk.locator.turn_index, []).append(chunk)

        cards: list[EvidenceCard] = []
        seen_ids: set[str] = set()

        for analysis in payload.get("analyses", []):
            req_id = analysis.get("requirement_id", "")
            if req_id not in req_map or req_id in seen_ids:
                continue
            seen_ids.add(req_id)

            quotes: list[SourceQuote] = []
            for q in analysis.get("quotes", []):
                turn_index = q.get("turn_index")
                quote_text = str(q.get("text", "")).strip()
                if not quote_text or turn_index is None:
                    continue
                turn_chunks = chunks_by_turn.get(turn_index, [])
                if turn_chunks and turn_chunks[0].locator:
                    quotes.append(
                        SourceQuote(
                            chunk_id=turn_chunks[0].id,
                            quote=quote_text,
                            locator=turn_chunks[0].locator,
                        )
                    )

            try:
                coverage = CoverageLabel(analysis.get("coverage_label", "no_evidence_found"))
            except ValueError:
                coverage = CoverageLabel.NONE

            cards.append(
                EvidenceCard(
                    requirement_id=req_id,
                    coverage_label=coverage,
                    quotes=quotes,
                    rationale=analysis.get("rationale", ""),
                    model_name=self.model,
                )
            )

        # Ensure every requirement has a card even if the model skipped it
        for req in requirements:
            if req.id not in seen_ids:
                cards.append(
                    EvidenceCard(
                        requirement_id=req.id,
                        coverage_label=CoverageLabel.NONE,
                        quotes=[],
                        rationale="No analysis returned for this requirement.",
                        model_name=self.model,
                    )
                )

        return cards

    # ------------------------------------------------------------------
    # Follow-up question generation
    # ------------------------------------------------------------------

    def generate_questions(
        self,
        requirements: list[Requirement],
        cards: list[EvidenceCard],
    ) -> list[dict[str, str]]:
        """Return targeted follow-up questions for weak/missing coverage gaps."""
        get_settings().require_llm()

        req_map = {r.id: r for r in requirements}
        gaps = [
            c for c in cards
            if c.coverage_label in (CoverageLabel.NONE, CoverageLabel.WEAK)
        ]
        if not gaps:
            return []

        lines: list[str] = []
        for card in gaps:
            req = req_map.get(card.requirement_id)
            if req:
                lines.append(
                    f'requirement_id={card.requirement_id!r} | "{req.text}" | '
                    f"coverage={card.coverage_label} | note: {card.rationale}"
                )

        prompt = (
            "For each gap below, generate 1-2 targeted follow-up interview questions.\n\n"
            "## Coverage Gaps\n" + "\n".join(lines) + "\n\n"
            "Return ONLY valid JSON:\n"
            '{"questions": [{"question": "...", "requirement_id": "...", "rationale": "..."}]}'
        )

        system = (
            "You are a technical hiring manager. Generate specific, behavioral or "
            "demonstrative interview questions (not yes/no) that directly probe the "
            "identified coverage gaps. Make questions concrete and role-specific."
        )

        settings = get_settings()
        client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        response = client.messages.create(
            model=self.model,
            max_tokens=1024,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        content = str(response.content[0].text).strip()
        if content.startswith("```"):
            _, _, rest = content.partition("\n")
            content = rest.rstrip("` \n")

        try:
            payload = json.loads(content)
        except json.JSONDecodeError:
            return []

        results: list[dict[str, str]] = []
        for q in payload.get("questions", []):
            req_id = q.get("requirement_id", "")
            req = req_map.get(req_id)
            results.append({
                "question": q.get("question", ""),
                "requirement": req.text if req else req_id,
                "rationale": q.get("rationale", ""),
            })
        return results
