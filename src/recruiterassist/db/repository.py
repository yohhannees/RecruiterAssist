from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from recruiterassist.domain.schemas import JobDescription, Requirement


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


class JDRepository:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def initialize(self) -> None:
        schema_path = Path(__file__).with_name("schema.sql")
        with self.connect() as conn:
            conn.executescript(schema_path.read_text(encoding="utf-8"))

    def add_job_description(
        self,
        *,
        title: str,
        raw_text: str,
        company: str | None = None,
        requirements: Iterable[Requirement] = (),
        jd_id: str | None = None,
    ) -> JobDescription:
        new_id = jd_id or f"jd_{uuid.uuid4().hex[:12]}"
        now = _utc_now_iso()

        prepared_requirements = [
            requirement.model_copy(update={"jd_id": new_id})
            for requirement in requirements
        ]

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO job_descriptions (id, title, company, raw_text, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (new_id, title, company, raw_text, now, now),
            )
            self._insert_requirements(conn, prepared_requirements)

        return JobDescription(
            id=new_id,
            title=title,
            company=company,
            raw_text=raw_text,
            requirements=prepared_requirements,
            created_at=_parse_dt(now),
            updated_at=_parse_dt(now),
        )

    def list_job_descriptions(self) -> list[JobDescription]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, company, raw_text, created_at, updated_at
                FROM job_descriptions
                ORDER BY updated_at DESC
                """
            ).fetchall()

        return [
            JobDescription(
                id=row["id"],
                title=row["title"],
                company=row["company"],
                raw_text=row["raw_text"],
                created_at=_parse_dt(row["created_at"]),
                updated_at=_parse_dt(row["updated_at"]),
            )
            for row in rows
        ]

    def get_job_description(self, jd_id: str) -> JobDescription | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT id, title, company, raw_text, created_at, updated_at
                FROM job_descriptions
                WHERE id = ?
                """,
                (jd_id,),
            ).fetchone()
            if row is None:
                return None
            requirements = self._load_requirements(conn, jd_id)

        return JobDescription(
            id=row["id"],
            title=row["title"],
            company=row["company"],
            raw_text=row["raw_text"],
            requirements=requirements,
            created_at=_parse_dt(row["created_at"]),
            updated_at=_parse_dt(row["updated_at"]),
        )

    def replace_requirements(self, jd_id: str, requirements: Iterable[Requirement]) -> list[Requirement]:
        now = _utc_now_iso()
        prepared_requirements = [
            requirement.model_copy(update={"jd_id": jd_id})
            for requirement in requirements
        ]

        with self.connect() as conn:
            conn.execute("DELETE FROM requirements WHERE jd_id = ?", (jd_id,))
            self._insert_requirements(conn, prepared_requirements)
            conn.execute(
                "UPDATE job_descriptions SET updated_at = ? WHERE id = ?",
                (now, jd_id),
            )

        return prepared_requirements

    def update_requirement(self, requirement: Requirement) -> Requirement:
        if requirement.jd_id is None:
            raise ValueError("Cannot update a requirement without jd_id.")

        now = _utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE requirements
                SET text = ?,
                    type = ?,
                    importance = ?,
                    normalized_query = ?,
                    order_index = ?,
                    details_json = ?,
                    metadata_json = ?,
                    updated_at = ?
                WHERE id = ? AND jd_id = ?
                """,
                (
                    requirement.text,
                    str(requirement.type),
                    str(requirement.importance),
                    requirement.normalized_query,
                    requirement.order_index,
                    json.dumps(requirement.details),
                    json.dumps(requirement.metadata),
                    now,
                    requirement.id,
                    requirement.jd_id,
                ),
            )
            conn.execute(
                "UPDATE job_descriptions SET updated_at = ? WHERE id = ?",
                (now, requirement.jd_id),
            )

        return requirement

    def _insert_requirements(
        self,
        conn: sqlite3.Connection,
        requirements: Iterable[Requirement],
    ) -> None:
        now = _utc_now_iso()
        conn.executemany(
            """
            INSERT INTO requirements (
                id,
                jd_id,
                text,
                type,
                importance,
                normalized_query,
                order_index,
                details_json,
                metadata_json,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    requirement.id,
                    requirement.jd_id,
                    requirement.text,
                    str(requirement.type),
                    str(requirement.importance),
                    requirement.normalized_query,
                    requirement.order_index,
                    json.dumps(requirement.details),
                    json.dumps(requirement.metadata),
                    now,
                    now,
                )
                for requirement in requirements
            ],
        )

    def delete_job_description(self, jd_id: str) -> bool:
        with self.connect() as conn:
            cursor = conn.execute(
                "DELETE FROM job_descriptions WHERE id = ?", (jd_id,)
            )
        return cursor.rowcount > 0

    def _load_requirements(self, conn: sqlite3.Connection, jd_id: str) -> list[Requirement]:
        rows = conn.execute(
            """
            SELECT id,
                   jd_id,
                   text,
                   type,
                   importance,
                   normalized_query,
                   order_index,
                   details_json,
                   metadata_json
            FROM requirements
            WHERE jd_id = ?
            ORDER BY order_index ASC
            """,
            (jd_id,),
        ).fetchall()

        return [
            Requirement(
                id=row["id"],
                jd_id=row["jd_id"],
                text=row["text"],
                type=row["type"],
                importance=row["importance"],
                normalized_query=row["normalized_query"],
                order_index=row["order_index"],
                details=json.loads(row["details_json"]),
                metadata=json.loads(row["metadata_json"]),
            )
            for row in rows
        ]
