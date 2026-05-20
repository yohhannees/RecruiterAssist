from __future__ import annotations

import uuid
from pathlib import Path

from recruiterassist.db.repository import JDRepository
from recruiterassist.domain.schemas import JobDescription, Requirement
from recruiterassist.jd.parser import JDParser


class JDLibrary:
    """Application-facing service for adding, selecting, and editing JDs."""

    def __init__(self, db_path: str | Path, parser: JDParser | None = None) -> None:
        self.repository = JDRepository(db_path)
        self.parser = parser or JDParser()

    def add_from_text(
        self,
        raw_text: str,
        *,
        title: str | None = None,
        company: str | None = None,
        jd_id: str | None = None,
    ) -> JobDescription:
        parsed = self.parser.parse(raw_text)
        new_id = jd_id or f"jd_{uuid.uuid4().hex[:12]}"
        requirements = self.parser.to_requirements(parsed, jd_id=new_id)

        return self.repository.add_job_description(
            jd_id=new_id,
            title=title or parsed.title,
            company=company or parsed.company,
            raw_text=raw_text,
            requirements=requirements,
        )

    def list_roles(self) -> list[JobDescription]:
        return self.repository.list_job_descriptions()

    def get_role(self, jd_id: str) -> JobDescription | None:
        return self.repository.get_job_description(jd_id)

    def replace_requirements(self, jd_id: str, requirements: list[Requirement]) -> list[Requirement]:
        return self.repository.replace_requirements(jd_id, requirements)

    def update_requirement(self, requirement: Requirement) -> Requirement:
        return self.repository.update_requirement(requirement)

    def delete_role(self, jd_id: str) -> bool:
        return self.repository.delete_job_description(jd_id)
