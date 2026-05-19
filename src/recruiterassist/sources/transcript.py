from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from pydantic import BaseModel

from recruiterassist.domain.schemas import (
    EvidenceChunk,
    SourceType,
    TranscriptLocator,
)


_TIMESTAMP_PATTERN = r"\d{1,2}:\d{2}(?::\d{2})?"
_SPEAKER_LINE_RE = re.compile(
    rf"""
    ^\s*
    (?:\[(?P<start_a>{_TIMESTAMP_PATTERN})(?:\s*[-–]\s*(?P<end_a>{_TIMESTAMP_PATTERN}))?\]\s*)?
    (?P<speaker>[A-Za-z][A-Za-z0-9 ._'’-]{{0,60}})
    (?:\s*\[(?P<start_b>{_TIMESTAMP_PATTERN})(?:\s*[-–]\s*(?P<end_b>{_TIMESTAMP_PATTERN}))?\])?
    \s*:\s*
    (?P<text>.*)
    $
    """,
    re.VERBOSE,
)
_INLINE_TIMESTAMP_RE = re.compile(
    rf"\[?{_TIMESTAMP_PATTERN}(?:\s*[-–]\s*{_TIMESTAMP_PATTERN})?\]?"
)
_FILLER_RE = re.compile(
    r"\b(?:um+|uh+|erm|hmm+|you know|i mean|sort of|kind of)\b[, ]*",
    re.IGNORECASE,
)
_LEADING_FILLER_RE = re.compile(r"^(?:so|yeah|yes|right|okay|ok)[, ]+", re.IGNORECASE)
_MULTISPACE_RE = re.compile(r"\s+")


class TranscriptTurn(BaseModel):
    turn_index: int
    speaker: str
    raw_text: str
    timestamp_start: str | None = None
    timestamp_end: str | None = None


class TranscriptSource:
    source_type = SourceType.TRANSCRIPT

    def __init__(
        self,
        *,
        path: str | Path | None = None,
        text: str | None = None,
        source_id: str | None = None,
        candidate_speakers: Iterable[str] = ("candidate", "applicant", "interviewee"),
        max_chunk_chars: int = 1400,
    ) -> None:
        if path is None and text is None:
            raise ValueError("TranscriptSource requires either path or text.")

        self.path = Path(path) if path is not None else None
        self.text = text
        self.source_id = source_id or (self.path.name if self.path else "transcript")
        self.candidate_speakers = {self._normalize_speaker(speaker) for speaker in candidate_speakers}
        self.max_chunk_chars = max_chunk_chars

    def extract(self, candidate_id: str) -> list[EvidenceChunk]:
        chunks: list[EvidenceChunk] = []
        for turn in self.parse_turns():
            if not self._is_candidate(turn.speaker):
                continue

            cleaned_text = self._clean_candidate_text(turn.raw_text)
            if not cleaned_text or self._is_scheduling_chatter(cleaned_text):
                continue

            for chunk_index, chunk_text in enumerate(self._split_text(cleaned_text), start=1):
                chunk_suffix = f"{turn.turn_index:04d}"
                if chunk_index > 1:
                    chunk_suffix = f"{chunk_suffix}-{chunk_index}"

                chunks.append(
                    EvidenceChunk(
                        id=f"{candidate_id}:{self.source_id}:turn-{chunk_suffix}",
                        candidate_id=candidate_id,
                        source_id=self.source_id,
                        source_type=SourceType.TRANSCRIPT,
                        text=chunk_text,
                        locator=TranscriptLocator(
                            turn_index=turn.turn_index,
                            speaker=turn.speaker,
                            timestamp_start=turn.timestamp_start,
                            timestamp_end=turn.timestamp_end,
                        ),
                        metadata={
                            "chunk_index": chunk_index,
                            "raw_speaker": turn.speaker,
                        },
                    )
                )

        return chunks

    def parse_turns(self) -> list[TranscriptTurn]:
        turns: list[TranscriptTurn] = []
        current: TranscriptTurn | None = None

        for raw_line in self._load_text().splitlines():
            line = raw_line.strip()
            if not line:
                continue

            match = _SPEAKER_LINE_RE.match(line)
            if match:
                if current is not None:
                    turns.append(current)

                current = TranscriptTurn(
                    turn_index=len(turns) + 1,
                    speaker=match.group("speaker").strip(),
                    raw_text=match.group("text").strip(),
                    timestamp_start=match.group("start_a") or match.group("start_b"),
                    timestamp_end=match.group("end_a") or match.group("end_b"),
                )
            elif current is not None:
                current.raw_text = f"{current.raw_text} {line}".strip()

        if current is not None:
            turns.append(current)

        return turns

    def _load_text(self) -> str:
        if self.text is not None:
            return self.text
        if self.path is None:
            raise ValueError("TranscriptSource has neither text nor path.")
        return self.path.read_text(encoding="utf-8")

    def _is_candidate(self, speaker: str) -> bool:
        return self._normalize_speaker(speaker) in self.candidate_speakers

    def _normalize_speaker(self, speaker: str) -> str:
        normalized = speaker.lower().strip()
        normalized = re.sub(r"\s+", " ", normalized)
        return normalized

    def _clean_candidate_text(self, text: str) -> str:
        cleaned = _INLINE_TIMESTAMP_RE.sub(" ", text)
        cleaned = _FILLER_RE.sub("", cleaned)
        cleaned = _LEADING_FILLER_RE.sub("", cleaned)
        cleaned = _MULTISPACE_RE.sub(" ", cleaned)
        return cleaned.strip(" -")

    def _is_scheduling_chatter(self, text: str) -> bool:
        lowered = text.lower()
        scheduling_terms = (
            "can you hear",
            "hear me",
            "thanks for taking",
            "thank you for your time",
            "nice to meet",
            "calendar",
            "schedule",
            "reschedule",
            "time slot",
            "available next",
            "next week",
            "next steps",
            "send the invite",
            "join the call",
            "camera",
            "microphone",
        )
        evidence_terms = (
            "solidity",
            "ethereum",
            "defi",
            "smart contract",
            "foundry",
            "hardhat",
            "protocol",
            "evm",
            "audit",
            "security",
            "rust",
            "typescript",
        )
        if any(term in lowered for term in evidence_terms):
            return False
        return any(term in lowered for term in scheduling_terms)

    def _split_text(self, text: str) -> list[str]:
        if len(text) <= self.max_chunk_chars:
            return [text]

        sentences = re.split(r"(?<=[.!?])\s+", text)
        chunks: list[str] = []
        current = ""
        for sentence in sentences:
            if not current:
                current = sentence
                continue
            if len(current) + 1 + len(sentence) <= self.max_chunk_chars:
                current = f"{current} {sentence}"
            else:
                chunks.append(current)
                current = sentence
        if current:
            chunks.append(current)
        return chunks
