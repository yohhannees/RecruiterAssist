from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from typing import Any

import streamlit as st

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from recruiterassist.config import get_settings
from recruiterassist.domain.schemas import (
    CoverageLabel,
    EvidenceCard,
    EvidenceChunk,
    JobDescription,
    Requirement,
    RequirementImportance,
    RequirementType,
    TranscriptLocator,
)
from recruiterassist.jd.library import JDLibrary
from recruiterassist.jd.parser import JDParser
from recruiterassist.sources.analyzer import EvidenceAnalyzer
from recruiterassist.sources.transcript import TranscriptSource

SAMPLE_JD_PATH = ROOT / "data" / "samples" / "solidity_jd.md"
SAMPLE_TRANSCRIPT_PATH = ROOT / "data" / "samples" / "solidity_transcript.txt"

_COVERAGE_COLOR: dict[str, str] = {
    CoverageLabel.STRONG: "#16a34a",
    CoverageLabel.WEAK: "#d97706",
    CoverageLabel.NONE: "#6b7280",
    CoverageLabel.CONTRADICTING: "#dc2626",
}
_COVERAGE_LABEL: dict[str, str] = {
    CoverageLabel.STRONG: "Strong",
    CoverageLabel.WEAK: "Weak",
    CoverageLabel.NONE: "No Evidence",
    CoverageLabel.CONTRADICTING: "Contradicting",
}
_COVERAGE_ICON: dict[str, str] = {
    CoverageLabel.STRONG: "✅",
    CoverageLabel.WEAK: "⚠️",
    CoverageLabel.NONE: "—",
    CoverageLabel.CONTRADICTING: "❌",
}


# ---------------------------------------------------------------------------
# App entry point
# ---------------------------------------------------------------------------

def main() -> None:
    st.set_page_config(page_title="RecruiterAssist", layout="wide", page_icon="🔍")
    _inject_css()

    settings = get_settings()
    library = _get_library(str(settings.db_path), settings.llm_available)
    roles = library.list_roles()

    # Sidebar
    with st.sidebar:
        st.markdown("## 🔍 RecruiterAssist")
        st.caption("Evidence-based hiring. No hire/no-hire automation.")
        st.divider()

        # Parser status pill
        if settings.llm_available:
            st.success(f"LLM: {settings.anthropic_model}", icon="✓")
        else:
            st.warning("LLM: not configured", icon="!")
            st.caption("Set ANTHROPIC_API_KEY in .env to enable LLM parsing and analysis.")

        st.divider()
        st.subheader("Roles")

        if not roles:
            st.info("No roles yet. Add one in the JD Library tab.")
        else:
            for role in roles:
                col_name, col_del = st.columns([5, 1])
                with col_name:
                    is_selected = st.session_state.get("selected_role_id") == role.id
                    label = f"**{role.title}**" if is_selected else role.title
                    if st.button(label, key=f"sel_{role.id}", use_container_width=True):
                        st.session_state["selected_role_id"] = role.id
                        st.rerun()
                with col_del:
                    if st.button("✕", key=f"del_{role.id}", help="Delete this role"):
                        st.session_state[f"confirm_delete_{role.id}"] = True
                        st.rerun()

                if st.session_state.get(f"confirm_delete_{role.id}"):
                    st.warning(f"Delete **{role.title}**?")
                    c1, c2 = st.columns(2)
                    if c1.button("Yes, delete", key=f"yes_{role.id}", type="primary"):
                        library.delete_role(role.id)
                        if st.session_state.get("selected_role_id") == role.id:
                            st.session_state.pop("selected_role_id", None)
                        st.session_state.pop(f"confirm_delete_{role.id}", None)
                        st.rerun()
                    if c2.button("Cancel", key=f"no_{role.id}"):
                        st.session_state.pop(f"confirm_delete_{role.id}", None)
                        st.rerun()

        st.divider()
        if st.button("Seed sample JD", use_container_width=True):
            _seed_sample_jd(library)
            st.rerun()

        st.write(f"`{settings.db_path}`")

    # Top metrics
    selected_role_id: str | None = st.session_state.get("selected_role_id")
    if selected_role_id is None and roles:
        selected_role_id = roles[0].id
        st.session_state["selected_role_id"] = selected_role_id

    selected_jd = library.get_role(selected_role_id) if selected_role_id else None

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Roles", len(roles))
    m2.metric("Requirements", len(selected_jd.requirements) if selected_jd else "—")
    chunks: list[EvidenceChunk] = st.session_state.get("transcript_chunks", [])
    m3.metric("Evidence chunks", len(chunks) if chunks else "—")
    cards: list[EvidenceCard] = st.session_state.get("analysis_cards", [])
    if cards:
        strong = sum(1 for c in cards if c.coverage_label == CoverageLabel.STRONG)
        m4.metric("Strong coverage", f"{strong}/{len(cards)}")
    else:
        m4.metric("Strong coverage", "—")

    st.divider()

    jd_tab, transcript_tab, analysis_tab = st.tabs(
        ["📋 JD Library", "🎙 Transcript", "🧠 Analysis"]
    )

    with jd_tab:
        _render_jd_library(library, selected_jd)

    with transcript_tab:
        _render_transcript_ingestion()

    with analysis_tab:
        _render_analysis(library, selected_jd, settings)


# ---------------------------------------------------------------------------
# Cached resources
# ---------------------------------------------------------------------------

@st.cache_resource
def _get_library(db_path: str, llm_available: bool) -> JDLibrary:
    return JDLibrary(db_path, parser=JDParser(use_llm=llm_available or None))


# ---------------------------------------------------------------------------
# JD Library tab
# ---------------------------------------------------------------------------

def _render_jd_library(library: JDLibrary, selected_jd: JobDescription | None) -> None:
    left, right = st.columns([1, 1.4], gap="large")

    with left:
        st.subheader("Add Job Description")

        uploaded = st.file_uploader(
            "Upload JD file (.md, .txt)",
            type=["md", "txt"],
            key="jd_uploader",
            help="Or paste the text directly below.",
        )
        default_text = ""
        if uploaded is not None:
            default_text = uploaded.read().decode("utf-8")
        elif SAMPLE_JD_PATH.exists():
            default_text = SAMPLE_JD_PATH.read_text(encoding="utf-8")

        with st.form("add_jd_form"):
            title = st.text_input("Title override", placeholder="Leave blank to auto-detect")
            company = st.text_input("Company")
            raw_text = st.text_area("Job description text", value=default_text, height=340)
            submitted = st.form_submit_button("Parse & Save", use_container_width=True, type="primary")

        if submitted:
            if raw_text.strip():
                with st.spinner("Parsing…"):
                    jd = library.add_from_text(
                        raw_text,
                        title=title.strip() or None,
                        company=company.strip() or None,
                    )
                st.success(f"Saved **{jd.title}** with {len(jd.requirements)} requirement(s).")
                st.session_state["selected_role_id"] = jd.id
                st.rerun()
            else:
                st.error("Paste or upload a job description before saving.")

    with right:
        st.subheader("Requirements")
        if selected_jd is None:
            st.info("Add or select a role to view and edit its requirements.")
            return

        company_str = f" · {selected_jd.company}" if selected_jd.company else ""
        st.markdown(f"**{selected_jd.title}**{company_str}")
        st.caption(f"ID: `{selected_jd.id}` · Updated {selected_jd.updated_at.date()}")

        edited_rows = st.data_editor(
            _requirements_to_rows(selected_jd.requirements),
            key=f"req_editor_{selected_jd.id}",
            use_container_width=True,
            num_rows="fixed",
            column_config={
                "order_index": st.column_config.NumberColumn("#", disabled=True, width="small"),
                "type": st.column_config.SelectboxColumn(
                    "Type",
                    options=[v.value for v in RequirementType],
                    required=True,
                ),
                "importance": st.column_config.SelectboxColumn(
                    "Importance",
                    options=[v.value for v in RequirementImportance],
                    required=True,
                ),
                "text": st.column_config.TextColumn("Requirement", required=True, width="large"),
                "normalized_query": st.column_config.TextColumn("Retrieval query", width="large"),
                "details": st.column_config.TextColumn("Details (comma-sep)"),
            },
            hide_index=True,
        )

        if st.button("Save edits", type="primary", use_container_width=True):
            reqs = _rows_to_requirements(selected_jd.id, edited_rows)
            library.replace_requirements(selected_jd.id, reqs)
            st.session_state.pop("analysis_cards", None)
            st.success("Requirements saved.")
            st.rerun()


# ---------------------------------------------------------------------------
# Transcript tab
# ---------------------------------------------------------------------------

def _render_transcript_ingestion() -> None:
    st.subheader("Transcript Evidence Extraction")

    col_a, col_b = st.columns(2)
    with col_a:
        candidate_id = st.text_input(
            "Candidate ID",
            value=st.session_state.get("candidate_id", "candidate_001"),
            key="candidate_id_input",
        )
    with col_b:
        candidate_speakers = st.text_input(
            "Candidate speaker labels (comma-separated)",
            value="Candidate, Applicant, Interviewee",
        )

    uploaded_file = st.file_uploader("Upload transcript (.txt, .md)", type=["txt", "md"])

    if uploaded_file is not None:
        transcript_text = uploaded_file.read().decode("utf-8")
        source_name = uploaded_file.name
    else:
        transcript_text = SAMPLE_TRANSCRIPT_PATH.read_text(encoding="utf-8")
        source_name = SAMPLE_TRANSCRIPT_PATH.name

    transcript_text = st.text_area("Transcript", value=transcript_text, height=300)

    if st.button("Extract evidence chunks", type="primary", use_container_width=True):
        speakers = [s.strip() for s in candidate_speakers.split(",") if s.strip()]
        source = TranscriptSource(
            text=transcript_text,
            source_id=source_name,
            candidate_speakers=speakers,
        )
        turns = source.parse_turns()
        chunks = source.extract(candidate_id=candidate_id.strip() or "candidate")
        st.session_state["transcript_chunks"] = chunks
        st.session_state["transcript_turns_count"] = len(turns)
        st.session_state["candidate_id"] = candidate_id.strip()
        st.session_state.pop("analysis_cards", None)
        st.rerun()

    chunks: list[EvidenceChunk] = st.session_state.get("transcript_chunks", [])
    turns_count: int = st.session_state.get("transcript_turns_count", 0)

    if chunks:
        c1, c2, c3 = st.columns(3)
        c1.metric("Turns parsed", turns_count)
        c2.metric("Evidence chunks", len(chunks))
        speakers_found = sorted({
            chunk.locator.speaker
            for chunk in chunks
            if isinstance(chunk.locator, TranscriptLocator)
        })
        c3.metric("Speakers", ", ".join(speakers_found) or "—")

        st.dataframe(_chunks_to_rows(chunks), use_container_width=True, hide_index=True)
    else:
        st.info("Extract transcript chunks to see evidence here.")


# ---------------------------------------------------------------------------
# Analysis tab
# ---------------------------------------------------------------------------

def _render_analysis(
    library: JDLibrary,
    selected_jd: JobDescription | None,
    settings: Any,
) -> None:
    st.subheader("Requirement Analysis")

    if selected_jd is None:
        st.info("Select a role in the sidebar first.")
        return

    chunks: list[EvidenceChunk] = st.session_state.get("transcript_chunks", [])
    candidate_id: str = st.session_state.get("candidate_id", "candidate")

    col_info, col_run = st.columns([3, 1])
    with col_info:
        st.markdown(f"**Role:** {selected_jd.title}")
        st.markdown(f"**Candidate:** `{candidate_id}` · **Chunks:** {len(chunks)}")
    with col_run:
        run_disabled = not settings.llm_available or not chunks or not selected_jd.requirements
        tooltip = (
            "Set ANTHROPIC_API_KEY to enable analysis"
            if not settings.llm_available
            else ("Extract transcript chunks first" if not chunks else "")
        )
        run_clicked = st.button(
            "Run Analysis",
            type="primary",
            use_container_width=True,
            disabled=run_disabled,
            help=tooltip,
        )

    if run_clicked:
        analyzer = EvidenceAnalyzer()
        with st.spinner(f"Analysing {len(selected_jd.requirements)} requirements…"):
            try:
                cards = analyzer.analyze(selected_jd.requirements, chunks, candidate_id)
                st.session_state["analysis_cards"] = cards
                st.session_state["analysis_jd_id"] = selected_jd.id
            except RuntimeError as exc:
                st.error(str(exc))
                return
        st.rerun()

    cards: list[EvidenceCard] = st.session_state.get("analysis_cards", [])
    analysis_jd_id = st.session_state.get("analysis_jd_id")

    if not cards:
        if not settings.llm_available:
            st.warning("Add your ANTHROPIC_API_KEY to .env and restart to enable analysis.")
        elif not chunks:
            st.info("Go to the Transcript tab and extract evidence chunks first.")
        else:
            st.info("Click **Run Analysis** to grade requirements against the transcript evidence.")
        return

    if analysis_jd_id != selected_jd.id:
        st.warning("Analysis results are from a different role. Run analysis again to refresh.")

    # Summary scorecard
    req_map = {r.id: r for r in selected_jd.requirements}
    _render_coverage_summary(cards)
    st.divider()

    # Filter controls
    filter_col, sort_col = st.columns([2, 1])
    with filter_col:
        show_labels = st.multiselect(
            "Filter by coverage",
            options=list(_COVERAGE_LABEL.values()),
            default=list(_COVERAGE_LABEL.values()),
            key="analysis_filter",
        )
    with sort_col:
        sort_by = st.selectbox("Sort by", ["Requirement order", "Coverage"], key="analysis_sort")

    # Sort
    ordered_cards = list(cards)
    if sort_by == "Coverage":
        priority = {
            CoverageLabel.CONTRADICTING: 0,
            CoverageLabel.NONE: 1,
            CoverageLabel.WEAK: 2,
            CoverageLabel.STRONG: 3,
        }
        ordered_cards.sort(key=lambda c: priority.get(c.coverage_label, 99))

    # Render cards
    for card in ordered_cards:
        label_display = _COVERAGE_LABEL.get(card.coverage_label, card.coverage_label)
        if label_display not in show_labels:
            continue
        req = req_map.get(card.requirement_id)
        _render_evidence_card(card, req)

    # Export button
    st.divider()
    md_report = _build_export_markdown(selected_jd, cards, req_map, candidate_id)
    st.download_button(
        "Download report (.md)",
        data=md_report,
        file_name=f"analysis_{selected_jd.id}_{candidate_id}.md",
        mime="text/markdown",
        use_container_width=True,
    )


def _render_coverage_summary(cards: list[EvidenceCard]) -> None:
    counts = {label: 0 for label in _COVERAGE_LABEL}
    for card in cards:
        if card.coverage_label in counts:
            counts[card.coverage_label] += 1

    cols = st.columns(4)
    for col, (label_key, label_text) in zip(cols, _COVERAGE_LABEL.items()):
        color = _COVERAGE_COLOR[label_key]
        icon = _COVERAGE_ICON[label_key]
        col.markdown(
            f"""<div style="
                border-left: 4px solid {color};
                padding: 8px 12px;
                border-radius: 4px;
                background: rgba(0,0,0,0.02);
            ">
            <div style="font-size:22px;font-weight:700;color:{color}">{counts[label_key]}</div>
            <div style="font-size:12px;color:#555">{icon} {label_text}</div>
            </div>""",
            unsafe_allow_html=True,
        )


def _render_evidence_card(card: EvidenceCard, req: Requirement | None) -> None:
    color = _COVERAGE_COLOR.get(card.coverage_label, "#9ca3af")
    label = _COVERAGE_LABEL.get(card.coverage_label, card.coverage_label)
    icon = _COVERAGE_ICON.get(card.coverage_label, "—")

    req_text = req.text if req else card.requirement_id
    req_meta = f"{req.type} · {req.importance}" if req else ""

    badge = (
        f'<span style="'
        f"background:{color};color:white;padding:2px 10px;"
        f'border-radius:12px;font-size:12px;font-weight:600">'
        f"{icon} {label}</span>"
    )

    st.markdown(
        f"""<div style="border-left:3px solid {color};padding:10px 16px;
        margin:6px 0;border-radius:4px;background:rgba(0,0,0,0.02)">
        <div style="display:flex;justify-content:space-between;align-items:flex-start">
          <div>
            <span style="font-weight:600">{req_text}</span><br/>
            <span style="font-size:12px;color:#888">{req_meta}</span>
          </div>
          <div style="flex-shrink:0;margin-left:12px">{badge}</div>
        </div>
        <div style="margin-top:8px;font-size:14px;color:#444">{card.rationale}</div>
        </div>""",
        unsafe_allow_html=True,
    )

    if card.quotes:
        with st.expander(f"View {len(card.quotes)} quote(s)"):
            for q in card.quotes:
                locator = q.locator
                if isinstance(locator, TranscriptLocator):
                    ts = f" · {locator.timestamp_start}" if locator.timestamp_start else ""
                    source_line = f"Turn {locator.turn_index}{ts} · {locator.speaker}"
                else:
                    source_line = ""
                st.markdown(f"> *\"{q.quote}\"*")
                if source_line:
                    st.caption(source_line)


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def _build_export_markdown(
    jd: JobDescription,
    cards: list[EvidenceCard],
    req_map: dict[str, Requirement],
    candidate_id: str,
) -> str:
    lines: list[str] = [
        f"# Candidate Analysis Report",
        f"",
        f"**Role:** {jd.title}" + (f" · {jd.company}" if jd.company else ""),
        f"**Candidate:** {candidate_id}",
        f"**Date:** {date.today()}",
        f"",
        f"## Coverage Summary",
        f"",
        f"| Requirement | Type | Importance | Coverage |",
        f"|---|---|---|---|",
    ]
    for card in cards:
        req = req_map.get(card.requirement_id)
        req_text = req.text if req else card.requirement_id
        req_type = str(req.type) if req else "—"
        req_imp = str(req.importance) if req else "—"
        label = _COVERAGE_LABEL.get(card.coverage_label, card.coverage_label)
        lines.append(f"| {req_text} | {req_type} | {req_imp} | {label} |")

    lines += ["", "---", "", "## Detailed Evidence", ""]
    for card in cards:
        req = req_map.get(card.requirement_id)
        req_text = req.text if req else card.requirement_id
        label = _COVERAGE_LABEL.get(card.coverage_label, card.coverage_label)
        icon = _COVERAGE_ICON.get(card.coverage_label, "—")
        lines += [
            f"### {req_text}",
            f"**Coverage:** {icon} {label}",
            f"",
            f"{card.rationale}",
            f"",
        ]
        if card.quotes:
            lines.append("**Evidence quotes:**")
            for q in card.quotes:
                lines.append(f"")
                lines.append(f'> "{q.quote}"')
                locator = q.locator
                if isinstance(locator, TranscriptLocator):
                    ts = f" · {locator.timestamp_start}" if locator.timestamp_start else ""
                    lines.append(f"> *— Turn {locator.turn_index}{ts}, {locator.speaker}*")
        lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _seed_sample_jd(library: JDLibrary) -> None:
    jd_text = SAMPLE_JD_PATH.read_text(encoding="utf-8")
    sample_id = "sample_solidity_ethereum_developer"
    if library.get_role(sample_id) is None:
        library.add_from_text(jd_text, jd_id=sample_id)
    else:
        parsed = library.parser.parse(jd_text)
        library.replace_requirements(sample_id, library.parser.to_requirements(parsed, jd_id=sample_id))
    st.session_state["selected_role_id"] = sample_id


def _requirements_to_rows(requirements: list[Requirement]) -> list[dict[str, Any]]:
    return [
        {
            "id": req.id,
            "order_index": req.order_index,
            "type": str(req.type),
            "importance": str(req.importance),
            "text": req.text,
            "normalized_query": req.normalized_query,
            "details": ", ".join(req.details),
        }
        for req in requirements
    ]


def _rows_to_requirements(jd_id: str, rows: list[dict[str, Any]]) -> list[Requirement]:
    if hasattr(rows, "to_dict"):
        rows = rows.to_dict("records")
    return [
        Requirement(
            id=str(row["id"]),
            jd_id=jd_id,
            text=str(row["text"]).strip(),
            type=str(row["type"]),
            importance=str(row["importance"]),
            normalized_query=str(row.get("normalized_query", row["text"])).strip(),
            order_index=i,
            details=[
                d.strip()
                for d in str(row.get("details", "")).split(",")
                if d.strip()
            ],
        )
        for i, row in enumerate(rows, start=1)
    ]


def _chunks_to_rows(chunks: list[EvidenceChunk]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for chunk in chunks:
        locator = chunk.locator
        if isinstance(locator, TranscriptLocator):
            rows.append({
                "turn": locator.turn_index,
                "speaker": locator.speaker,
                "timestamp": locator.timestamp_start,
                "text": chunk.text,
            })
        else:
            rows.append({"turn": None, "speaker": None, "timestamp": None, "text": chunk.text})
    return rows


def _inject_css() -> None:
    st.markdown(
        """
        <style>
        /* Tighten sidebar role list buttons */
        section[data-testid="stSidebar"] .stButton button {
            text-align: left;
            font-size: 13px;
        }
        /* Metric value size */
        [data-testid="stMetricValue"] { font-size: 28px !important; }
        /* Remove default top padding on tabs */
        .stTabs [data-baseweb="tab-panel"] { padding-top: 1rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
