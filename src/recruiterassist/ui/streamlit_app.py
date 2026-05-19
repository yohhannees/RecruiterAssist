from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import streamlit as st

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from recruiterassist.config import get_settings
from recruiterassist.domain.schemas import Requirement, RequirementImportance, RequirementType
from recruiterassist.jd.library import JDLibrary
from recruiterassist.jd.parser import JDParser
from recruiterassist.sources.transcript import TranscriptSource


SAMPLE_JD_PATH = ROOT / "data" / "samples" / "solidity_jd.md"
SAMPLE_TRANSCRIPT_PATH = ROOT / "data" / "samples" / "solidity_transcript.txt"


def main() -> None:
    st.set_page_config(page_title="RecruiterAssist", layout="wide")
    settings = get_settings()
    library = _get_library(str(settings.db_path))

    st.title("RecruiterAssist")
    st.caption("Decision support with cited evidence per requirement. No hire/no-hire automation.")

    with st.sidebar:
        st.subheader("Workspace")
        st.write(f"SQLite: `{settings.db_path}`")
        if st.button("Seed sample JD", use_container_width=True):
            _seed_sample_jd(library)
            st.rerun()

        st.divider()
        st.subheader("Parser")
        st.write("Anthropic parser: " + ("available" if settings.anthropic_api_key else "not configured"))

    roles = library.list_roles()
    selected_role = _select_role(roles)

    jd_tab, transcript_tab, analysis_tab = st.tabs(["JD Library", "Transcript", "Analysis"])

    with jd_tab:
        _render_jd_library(library, selected_role)

    with transcript_tab:
        _render_transcript_ingestion()

    with analysis_tab:
        _render_analysis_placeholder(library, selected_role)


@st.cache_resource
def _get_library(db_path: str) -> JDLibrary:
    return JDLibrary(db_path, parser=JDParser(use_llm=False))


def _select_role(roles: list[Any]) -> str | None:
    if not roles:
        return None

    options = {f"{role.title} ({role.id})": role.id for role in roles}
    selected = st.sidebar.selectbox("Role", options=list(options.keys()))
    return options[selected] if selected else None


def _seed_sample_jd(library: JDLibrary) -> None:
    jd_text = SAMPLE_JD_PATH.read_text(encoding="utf-8")
    sample_id = "sample_solidity_ethereum_developer"
    if library.get_role(sample_id) is None:
        library.add_from_text(jd_text, jd_id=sample_id)
    else:
        parsed = library.parser.parse(jd_text)
        library.replace_requirements(sample_id, library.parser.to_requirements(parsed, jd_id=sample_id))


def _render_jd_library(library: JDLibrary, selected_role: str | None) -> None:
    left, right = st.columns([0.9, 1.4], gap="large")

    with left:
        st.subheader("Add JD")
        default_jd_text = SAMPLE_JD_PATH.read_text(encoding="utf-8") if SAMPLE_JD_PATH.exists() else ""
        with st.form("add_jd_form"):
            title = st.text_input("Title override")
            company = st.text_input("Company")
            raw_text = st.text_area("Job description", value=default_jd_text, height=360)
            submitted = st.form_submit_button("Parse and save", use_container_width=True)

        if submitted:
            if raw_text.strip():
                job_description = library.add_from_text(
                    raw_text,
                    title=title.strip() or None,
                    company=company.strip() or None,
                )
                st.success(f"Saved {job_description.title}")
                st.rerun()
            else:
                st.error("Paste a job description before saving.")

    with right:
        st.subheader("Requirements")
        if selected_role is None:
            st.info("Add or seed a JD to edit requirements.")
            return

        job_description = library.get_role(selected_role)
        if job_description is None:
            st.warning("Selected JD was not found.")
            return

        st.markdown(f"**{job_description.title}**")
        edited_rows = st.data_editor(
            _requirements_to_rows(job_description.requirements),
            key=f"requirements_editor_{job_description.id}",
            use_container_width=True,
            num_rows="fixed",
            column_config={
                "order_index": st.column_config.NumberColumn("#", disabled=True, width="small"),
                "type": st.column_config.SelectboxColumn(
                    "Type",
                    options=[item.value for item in RequirementType],
                    required=True,
                ),
                "importance": st.column_config.SelectboxColumn(
                    "Importance",
                    options=[item.value for item in RequirementImportance],
                    required=True,
                ),
                "text": st.column_config.TextColumn("Requirement", required=True, width="large"),
                "normalized_query": st.column_config.TextColumn("Retrieval query", required=True, width="large"),
                "details": st.column_config.TextColumn("Details"),
            },
            hide_index=True,
        )

        if st.button("Save requirement edits", type="primary", use_container_width=True):
            requirements = _rows_to_requirements(job_description.id, edited_rows)
            library.replace_requirements(job_description.id, requirements)
            st.success("Requirements saved.")
            st.rerun()


def _requirements_to_rows(requirements: list[Requirement]) -> list[dict[str, Any]]:
    return [
        {
            "id": requirement.id,
            "order_index": requirement.order_index,
            "type": str(requirement.type),
            "importance": str(requirement.importance),
            "text": requirement.text,
            "normalized_query": requirement.normalized_query,
            "details": ", ".join(requirement.details),
        }
        for requirement in requirements
    ]


def _rows_to_requirements(jd_id: str, rows: list[dict[str, Any]]) -> list[Requirement]:
    if hasattr(rows, "to_dict"):
        rows = rows.to_dict("records")

    requirements: list[Requirement] = []
    for index, row in enumerate(rows, start=1):
        details = [
            detail.strip()
            for detail in str(row.get("details", "")).split(",")
            if detail.strip()
        ]
        requirements.append(
            Requirement(
                id=str(row["id"]),
                jd_id=jd_id,
                text=str(row["text"]).strip(),
                type=str(row["type"]),
                importance=str(row["importance"]),
                normalized_query=str(row["normalized_query"]).strip(),
                order_index=index,
                details=details,
            )
        )
    return requirements


def _render_transcript_ingestion() -> None:
    st.subheader("Transcript Evidence")
    uploaded_file = st.file_uploader("Transcript file", type=["txt", "md"])
    candidate_id = st.text_input("Candidate ID", value="sample_candidate_maya")
    candidate_speakers = st.text_input(
        "Candidate speakers",
        value="Candidate, Applicant, Interviewee",
    )

    if uploaded_file is not None:
        transcript_text = uploaded_file.read().decode("utf-8")
    else:
        transcript_text = SAMPLE_TRANSCRIPT_PATH.read_text(encoding="utf-8")

    transcript_text = st.text_area("Transcript", value=transcript_text, height=320)

    if st.button("Extract evidence chunks", type="primary", use_container_width=True):
        speakers = [speaker.strip() for speaker in candidate_speakers.split(",") if speaker.strip()]
        source = TranscriptSource(
            text=transcript_text,
            source_id=uploaded_file.name if uploaded_file is not None else SAMPLE_TRANSCRIPT_PATH.name,
            candidate_speakers=speakers,
        )
        turns = source.parse_turns()
        chunks = source.extract(candidate_id=candidate_id.strip() or "candidate")
        st.session_state["transcript_chunks"] = chunks
        st.session_state["transcript_turns_count"] = len(turns)

    chunks = st.session_state.get("transcript_chunks", [])
    turns_count = st.session_state.get("transcript_turns_count", 0)
    if chunks:
        col_a, col_b, col_c = st.columns(3)
        col_a.metric("Turns parsed", turns_count)
        col_b.metric("Evidence chunks", len(chunks))
        col_c.metric("Speakers emitted", ", ".join(sorted({chunk.locator.speaker for chunk in chunks if chunk.locator})))
        st.dataframe(_chunks_to_rows(chunks), use_container_width=True, hide_index=True)


def _chunks_to_rows(chunks: list[Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for chunk in chunks:
        locator = chunk.locator
        rows.append(
            {
                "turn": locator.turn_index if locator else None,
                "speaker": locator.speaker if locator else None,
                "timestamp": locator.timestamp_start if locator else None,
                "text": chunk.text,
            }
        )
    return rows


def _render_analysis_placeholder(library: JDLibrary, selected_role: str | None) -> None:
    st.subheader("Requirement Analysis")
    if selected_role is None:
        st.info("Select a JD first.")
        return

    job_description = library.get_role(selected_role)
    chunks = st.session_state.get("transcript_chunks", [])
    if job_description is None:
        st.warning("Selected JD was not found.")
        return

    left, right = st.columns(2, gap="large")
    with left:
        st.markdown("**Selected requirements**")
        st.dataframe(_requirements_to_rows(job_description.requirements), use_container_width=True, hide_index=True)
    with right:
        st.markdown("**Candidate transcript chunks**")
        if chunks:
            st.dataframe(_chunks_to_rows(chunks), use_container_width=True, hide_index=True)
        else:
            st.info("Extract transcript chunks before analysis.")

    st.warning("Retrieval, LLM evidence cards, scoring, and reports are the next backend build step.")


if __name__ == "__main__":
    main()
