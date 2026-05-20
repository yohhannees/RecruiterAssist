from __future__ import annotations

import sys
from datetime import date, datetime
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
from recruiterassist.ui.pdf_report import generate_pdf

SAMPLE_JD_PATH = ROOT / "data" / "samples" / "solidity_jd.md"
SAMPLE_TRANSCRIPT_PATH = ROOT / "data" / "samples" / "solidity_transcript.txt"

_COLOR = {
    CoverageLabel.STRONG: "#16a34a",
    CoverageLabel.WEAK: "#d97706",
    CoverageLabel.NONE: "#6b7280",
    CoverageLabel.CONTRADICTING: "#dc2626",
}
_LABEL = {
    CoverageLabel.STRONG: "Strong",
    CoverageLabel.WEAK: "Weak",
    CoverageLabel.NONE: "No Evidence",
    CoverageLabel.CONTRADICTING: "Contradicting",
}
_ICON = {
    CoverageLabel.STRONG: "✅",
    CoverageLabel.WEAK: "⚠️",
    CoverageLabel.NONE: "—",
    CoverageLabel.CONTRADICTING: "❌",
}

# ──────────────────────────────────────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────────────────────────────────────

def main() -> None:
    st.set_page_config(
        page_title="RecruiterAssist",
        layout="wide",
        page_icon="🔍",
        initial_sidebar_state="expanded",
    )
    _inject_css()

    settings = get_settings()
    library = _get_library(str(settings.db_path), settings.llm_available)
    roles = library.list_roles()

    # ── Sidebar ───────────────────────────────────────────────────────────
    with st.sidebar:
        st.markdown(
            """
            <div class="brand">
                <span class="brand-icon">🔍</span>
                <span class="brand-name">RecruiterAssist</span>
            </div>
            <p class="brand-tagline">Evidence-based hiring.<br>No automated decisions.</p>
            """,
            unsafe_allow_html=True,
        )

        # LLM status
        if settings.llm_available:
            st.markdown(
                f'<div class="status-pill status-ok">✓ LLM active · {settings.anthropic_model}</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div class="status-pill status-warn">! LLM not configured — set ANTHROPIC_API_KEY</div>',
                unsafe_allow_html=True,
            )

        st.markdown('<div class="sidebar-divider"></div>', unsafe_allow_html=True)
        st.markdown('<p class="sidebar-section-label">ROLES</p>', unsafe_allow_html=True)

        if not roles:
            st.markdown('<p class="sidebar-empty">No roles yet. Add one in the JD Library tab.</p>', unsafe_allow_html=True)
        else:
            for role in roles:
                is_selected = st.session_state.get("selected_role_id") == role.id
                sel_cls = "role-card role-card-selected" if is_selected else "role-card"
                req_count = "— reqs"
                # Avoid hitting DB for count; show "selected" only
                col_btn, col_del = st.columns([5, 1])
                with col_btn:
                    if st.button(
                        role.title,
                        key=f"sel_{role.id}",
                        use_container_width=True,
                        type="primary" if is_selected else "secondary",
                    ):
                        st.session_state["selected_role_id"] = role.id
                        st.session_state.pop("analysis_cards", None)
                        st.rerun()
                with col_del:
                    if st.button("✕", key=f"del_{role.id}", help="Delete role"):
                        st.session_state[f"confirm_del_{role.id}"] = True
                        st.rerun()

                if st.session_state.get(f"confirm_del_{role.id}"):
                    st.warning(f"Delete **{role.title}**?")
                    ca, cb = st.columns(2)
                    if ca.button("Delete", key=f"yes_{role.id}", type="primary"):
                        library.delete_role(role.id)
                        if st.session_state.get("selected_role_id") == role.id:
                            st.session_state.pop("selected_role_id", None)
                        st.session_state.pop(f"confirm_del_{role.id}", None)
                        st.rerun()
                    if cb.button("Cancel", key=f"no_{role.id}"):
                        st.session_state.pop(f"confirm_del_{role.id}", None)
                        st.rerun()

        st.markdown('<div class="sidebar-divider"></div>', unsafe_allow_html=True)
        if st.button("⊕ Seed sample JD", use_container_width=True):
            _seed_sample_jd(library)
            st.rerun()

        # Mini analysis summary in sidebar
        cards: list[EvidenceCard] = st.session_state.get("analysis_cards", [])
        if cards:
            st.markdown('<div class="sidebar-divider"></div>', unsafe_allow_html=True)
            st.markdown('<p class="sidebar-section-label">LAST ANALYSIS</p>', unsafe_allow_html=True)
            counts = {k: sum(1 for c in cards if c.coverage_label == k) for k in _LABEL}
            total = len(cards)
            _sidebar_coverage_bar(counts, total)

        st.markdown(f'<p class="sidebar-db-path">{settings.db_path}</p>', unsafe_allow_html=True)

    # ── Select active role ────────────────────────────────────────────────
    selected_role_id: str | None = st.session_state.get("selected_role_id")
    if selected_role_id is None and roles:
        selected_role_id = roles[0].id
        st.session_state["selected_role_id"] = selected_role_id
    selected_jd = library.get_role(selected_role_id) if selected_role_id else None

    # ── Top metric strip ──────────────────────────────────────────────────
    chunks: list[EvidenceChunk] = st.session_state.get("transcript_chunks", [])
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        _metric_card("Roles", len(roles))
    with m2:
        _metric_card("Requirements", len(selected_jd.requirements) if selected_jd else "—")
    with m3:
        _metric_card("Evidence chunks", len(chunks) if chunks else "—")
    with m4:
        if cards:
            strong = counts[CoverageLabel.STRONG]
            _metric_card("Strong coverage", f"{strong}/{len(cards)}")
        else:
            _metric_card("Strong coverage", "—")

    st.markdown("<div style='margin-top:1rem'></div>", unsafe_allow_html=True)

    jd_tab, transcript_tab, analysis_tab, history_tab = st.tabs(
        ["📋 JD Library", "🎙 Transcript", "🧠 Analysis", "📂 History"]
    )
    with jd_tab:
        _render_jd_library(library, selected_jd)
    with transcript_tab:
        _render_transcript(settings)
    with analysis_tab:
        _render_analysis(library, selected_jd, settings)
    with history_tab:
        _render_history()


# ──────────────────────────────────────────────────────────────────────────────
# Cached resources
# ──────────────────────────────────────────────────────────────────────────────

@st.cache_resource
def _get_library(db_path: str, llm_available: bool) -> JDLibrary:
    return JDLibrary(db_path, parser=JDParser(use_llm=llm_available or None))


# ──────────────────────────────────────────────────────────────────────────────
# JD Library tab
# ──────────────────────────────────────────────────────────────────────────────

def _render_jd_library(library: JDLibrary, selected_jd: JobDescription | None) -> None:
    left, right = st.columns([1, 1.5], gap="large")

    with left:
        st.subheader("Add Job Description")
        uploaded = st.file_uploader(
            "Upload .md or .txt",
            type=["md", "txt"],
            key="jd_uploader",
            help="Or paste the JD text directly below.",
        )
        default_text = ""
        if uploaded is not None:
            default_text = uploaded.read().decode("utf-8")
        elif SAMPLE_JD_PATH.exists():
            default_text = SAMPLE_JD_PATH.read_text(encoding="utf-8")

        with st.form("add_jd_form"):
            title = st.text_input("Title override", placeholder="Auto-detected from text")
            company = st.text_input("Company")
            raw_text = st.text_area("Job description", value=default_text, height=320)
            submitted = st.form_submit_button(
                "Parse & Save", use_container_width=True, type="primary"
            )

        if submitted:
            if raw_text.strip():
                with st.spinner("Parsing…"):
                    jd = library.add_from_text(
                        raw_text,
                        title=title.strip() or None,
                        company=company.strip() or None,
                    )
                st.success(f"Saved **{jd.title}** ({len(jd.requirements)} requirements).")
                st.session_state["selected_role_id"] = jd.id
                st.rerun()
            else:
                st.error("Paste or upload a job description first.")

    with right:
        st.subheader("Requirements")
        if selected_jd is None:
            _empty_state("📋", "No role selected", "Add a job description or select a role from the sidebar.")
            return

        company_str = f" · {selected_jd.company}" if selected_jd.company else ""
        st.markdown(
            f'<div class="jd-header"><span class="jd-title">{selected_jd.title}</span>'
            f'<span class="jd-meta">{company_str} · ID: {selected_jd.id}</span></div>',
            unsafe_allow_html=True,
        )

        edited_rows = st.data_editor(
            _requirements_to_rows(selected_jd.requirements),
            key=f"req_editor_{selected_jd.id}",
            use_container_width=True,
            num_rows="fixed",
            column_config={
                "order_index": st.column_config.NumberColumn("#", disabled=True, width="small"),
                "type": st.column_config.SelectboxColumn(
                    "Type", options=[v.value for v in RequirementType], required=True,
                ),
                "importance": st.column_config.SelectboxColumn(
                    "Importance", options=[v.value for v in RequirementImportance], required=True,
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
            st.success("Requirements updated.")
            st.rerun()


# ──────────────────────────────────────────────────────────────────────────────
# Transcript tab
# ──────────────────────────────────────────────────────────────────────────────

def _render_transcript(settings: Any) -> None:
    st.subheader("Transcript Evidence Extraction")

    col_id, col_spk = st.columns(2)
    with col_id:
        candidate_id = st.text_input(
            "Candidate ID",
            value=st.session_state.get("candidate_id", "candidate_001"),
        )
    with col_spk:
        speakers_raw = st.text_input(
            "Candidate speaker labels (comma-separated)",
            value="Candidate, Applicant, Interviewee",
        )

    uploaded = st.file_uploader("Upload transcript (.txt, .md)", type=["txt", "md"])
    if uploaded is not None:
        transcript_text = uploaded.read().decode("utf-8")
        source_name = uploaded.name
    else:
        transcript_text = SAMPLE_TRANSCRIPT_PATH.read_text(encoding="utf-8")
        source_name = SAMPLE_TRANSCRIPT_PATH.name

    transcript_text = st.text_area("Transcript", value=transcript_text, height=280)

    if st.button("Extract evidence chunks", type="primary", use_container_width=True):
        speakers = [s.strip() for s in speakers_raw.split(",") if s.strip()]
        source = TranscriptSource(
            text=transcript_text,
            source_id=source_name,
            candidate_speakers=speakers,
        )
        turns = source.parse_turns()
        chunks = source.extract(candidate_id=candidate_id.strip() or "candidate")
        st.session_state.update(
            transcript_chunks=chunks,
            transcript_turns_count=len(turns),
            candidate_id=candidate_id.strip(),
        )
        st.session_state.pop("analysis_cards", None)
        st.rerun()

    chunks: list[EvidenceChunk] = st.session_state.get("transcript_chunks", [])
    turns_count: int = st.session_state.get("transcript_turns_count", 0)

    if not chunks:
        st.markdown("<div style='margin-top:2rem'></div>", unsafe_allow_html=True)
        _empty_state("🎙", "No evidence extracted yet", "Click **Extract evidence chunks** to parse the transcript above.")
        return

    # Stats
    speakers_found = sorted({
        c.locator.speaker for c in chunks if isinstance(c.locator, TranscriptLocator)
    })
    c1, c2, c3 = st.columns(3)
    _metric_card_col(c1, "Turns parsed", turns_count)
    _metric_card_col(c2, "Evidence chunks", len(chunks))
    _metric_card_col(c3, "Speakers extracted", ", ".join(speakers_found) or "—")

    st.markdown("<div style='margin-top:1rem'></div>", unsafe_allow_html=True)
    st.dataframe(_chunks_to_rows(chunks), use_container_width=True, hide_index=True)


# ──────────────────────────────────────────────────────────────────────────────
# Analysis tab
# ──────────────────────────────────────────────────────────────────────────────

def _render_analysis(
    library: JDLibrary,
    selected_jd: JobDescription | None,
    settings: Any,
) -> None:
    st.subheader("Requirement Analysis")

    if selected_jd is None:
        _empty_state("🧠", "No role selected", "Select a role from the sidebar first.")
        return

    chunks: list[EvidenceChunk] = st.session_state.get("transcript_chunks", [])
    candidate_id: str = st.session_state.get("candidate_id", "candidate")

    # ── Control bar ───────────────────────────────────────────────────────
    info_col, btn_col = st.columns([4, 1])
    with info_col:
        st.markdown(
            f'<div class="analysis-header">'
            f'<span class="ah-role">{selected_jd.title}</span>'
            f'<span class="ah-sep">·</span>'
            f'<span class="ah-candidate">Candidate: {candidate_id}</span>'
            f'<span class="ah-sep">·</span>'
            f'<span class="ah-chunks">{len(chunks)} chunks</span>'
            f'<span class="ah-sep">·</span>'
            f'<span class="ah-reqs">{len(selected_jd.requirements)} requirements</span>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with btn_col:
        disabled = not settings.llm_available or not chunks or not selected_jd.requirements
        tooltip = (
            "Set ANTHROPIC_API_KEY in .env"
            if not settings.llm_available
            else ("Extract transcript first" if not chunks else "")
        )
        run_clicked = st.button(
            "▶ Run Analysis",
            type="primary",
            use_container_width=True,
            disabled=disabled,
            help=tooltip or None,
        )

    if run_clicked:
        analyzer = EvidenceAnalyzer()
        with st.spinner(f"Analysing {len(selected_jd.requirements)} requirements with Claude…"):
            try:
                cards = analyzer.analyze(selected_jd.requirements, chunks, candidate_id)
            except RuntimeError as exc:
                st.error(str(exc))
                return
        st.session_state["analysis_cards"] = cards
        st.session_state["analysis_jd_id"] = selected_jd.id
        st.session_state.pop("interview_questions", None)

        # Save to history
        history: list[dict[str, Any]] = st.session_state.get("analysis_history", [])
        history.insert(0, {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "jd_id": selected_jd.id,
            "jd_title": selected_jd.title,
            "candidate_id": candidate_id,
            "cards": cards,
            "requirements": selected_jd.requirements,
        })
        st.session_state["analysis_history"] = history[:20]
        st.rerun()

    cards: list[EvidenceCard] = st.session_state.get("analysis_cards", [])
    analysis_jd_id = st.session_state.get("analysis_jd_id")

    if not cards:
        if not settings.llm_available:
            st.markdown("<div style='margin-top:2rem'></div>", unsafe_allow_html=True)
            _empty_state(
                "🔑",
                "API key not configured",
                "Add `ANTHROPIC_API_KEY` to your `.env` file and restart the app.",
            )
        elif not chunks:
            _empty_state("🎙", "No transcript loaded", "Go to the **Transcript** tab and extract evidence chunks first.")
        else:
            _empty_state("▶", "Ready to analyse", "Click **Run Analysis** to grade requirements against the transcript evidence.")
        return

    if analysis_jd_id != selected_jd.id:
        st.warning("These results are from a different role. Run analysis again to refresh.")

    req_map = {r.id: r for r in selected_jd.requirements}

    # ── Coverage bar ──────────────────────────────────────────────────────
    counts = {k: sum(1 for c in cards if c.coverage_label == k) for k in _LABEL}
    _coverage_bar(counts, len(cards))
    st.markdown("<div style='margin-top:1.25rem'></div>", unsafe_allow_html=True)

    # ── Filters ───────────────────────────────────────────────────────────
    fc, sc = st.columns([3, 1])
    with fc:
        show_labels = st.multiselect(
            "Show coverage",
            options=list(_LABEL.values()),
            default=list(_LABEL.values()),
        )
    with sc:
        sort_by = st.selectbox("Sort", ["Requirement order", "Coverage priority"])

    ordered = list(cards)
    if sort_by == "Coverage priority":
        prio = {CoverageLabel.CONTRADICTING: 0, CoverageLabel.NONE: 1, CoverageLabel.WEAK: 2, CoverageLabel.STRONG: 3}
        ordered.sort(key=lambda c: prio.get(c.coverage_label, 99))

    for card in ordered:
        if _LABEL.get(card.coverage_label) not in show_labels:
            continue
        _evidence_card(card, req_map.get(card.requirement_id))

    # ── Follow-up question generator ──────────────────────────────────────
    st.markdown("<div style='margin-top:1.5rem'></div>", unsafe_allow_html=True)
    st.divider()
    st.markdown("### 💬 Follow-up Interview Questions")

    questions: list[dict[str, str]] = st.session_state.get("interview_questions", [])
    gaps = sum(1 for c in cards if c.coverage_label in (CoverageLabel.NONE, CoverageLabel.WEAK))

    gen_col, _ = st.columns([2, 3])
    with gen_col:
        gen_disabled = not settings.llm_available or gaps == 0
        gen_label = (
            "No gaps to address"
            if gaps == 0
            else f"Generate questions for {gaps} gap(s)"
        )
        if st.button(gen_label, disabled=gen_disabled, use_container_width=True):
            analyzer = EvidenceAnalyzer()
            with st.spinner("Generating follow-up questions…"):
                try:
                    questions = analyzer.generate_questions(selected_jd.requirements, cards)
                    st.session_state["interview_questions"] = questions
                except RuntimeError as exc:
                    st.error(str(exc))
            st.rerun()

    if questions:
        for i, q in enumerate(questions, 1):
            _question_card(i, q)
    elif gaps == 0:
        st.success("All requirements have strong evidence — no follow-up questions needed.")
    else:
        st.caption("Click the button above to generate AI-suggested follow-up questions for uncovered requirements.")

    # ── Export ────────────────────────────────────────────────────────────
    st.divider()
    dl1, dl2 = st.columns(2)
    md_report = _build_markdown(selected_jd, cards, req_map, candidate_id, questions)
    with dl1:
        st.download_button(
            "⬇ Download Markdown report",
            data=md_report,
            file_name=f"analysis_{selected_jd.id}_{candidate_id}.md",
            mime="text/markdown",
            use_container_width=True,
        )
    with dl2:
        try:
            pdf_bytes = generate_pdf(selected_jd, cards, req_map, candidate_id, questions or None)
            st.download_button(
                "⬇ Download PDF scorecard",
                data=pdf_bytes,
                file_name=f"scorecard_{selected_jd.id}_{candidate_id}.pdf",
                mime="application/pdf",
                use_container_width=True,
            )
        except RuntimeError as exc:
            st.caption(f"PDF unavailable: {exc}")


# ──────────────────────────────────────────────────────────────────────────────
# History tab
# ──────────────────────────────────────────────────────────────────────────────

def _render_history() -> None:
    st.subheader("Analysis History")
    history: list[dict[str, Any]] = st.session_state.get("analysis_history", [])

    if not history:
        _empty_state("📂", "No history yet", "Run an analysis to see past results here.")
        return

    for i, run in enumerate(history):
        cards: list[EvidenceCard] = run["cards"]
        counts = {k: sum(1 for c in cards if c.coverage_label == k) for k in _LABEL}
        strong_pct = int(counts[CoverageLabel.STRONG] / len(cards) * 100) if cards else 0

        with st.expander(
            f"**{run['jd_title']}** · {run['candidate_id']} · {run['timestamp']}  "
            f"— {strong_pct}% strong",
            expanded=(i == 0),
        ):
            _coverage_bar(counts, len(cards))
            st.markdown("<div style='margin-top:0.75rem'></div>", unsafe_allow_html=True)

            req_map = {r.id: r for r in run["requirements"]}
            for card in cards:
                req = req_map.get(card.requirement_id)
                req_text = req.text if req else card.requirement_id
                color = _COLOR.get(card.coverage_label, "#9ca3af")
                icon = _ICON.get(card.coverage_label, "—")
                label = _LABEL.get(card.coverage_label, "")
                st.markdown(
                    f'<div style="display:flex;align-items:center;gap:10px;'
                    f'padding:6px 0;border-bottom:1px solid #f1f5f9">'
                    f'<span style="font-size:14px;color:{color};font-weight:700;width:24px">{icon}</span>'
                    f'<span style="font-size:14px;flex:1">{req_text}</span>'
                    f'<span style="font-size:12px;color:{color};font-weight:600">{label}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            if st.button("Load this analysis", key=f"load_run_{i}"):
                st.session_state["analysis_cards"] = cards
                st.session_state["analysis_jd_id"] = run["jd_id"]
                st.session_state["candidate_id"] = run["candidate_id"]
                st.rerun()


# ──────────────────────────────────────────────────────────────────────────────
# UI components
# ──────────────────────────────────────────────────────────────────────────────

def _metric_card(label: str, value: Any) -> None:
    st.markdown(
        f'<div class="metric-card">'
        f'<div class="metric-value">{value}</div>'
        f'<div class="metric-label">{label}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def _metric_card_col(col: Any, label: str, value: Any) -> None:
    with col:
        _metric_card(label, value)


def _coverage_bar(counts: dict, total: int) -> None:
    if total == 0:
        return
    pcts = {k: counts.get(k, 0) / total * 100 for k in _LABEL}
    bar = "".join(
        f'<div style="background:{_COLOR[k]};width:{pcts[k]:.1f}%;'
        f'transition:width 0.4s ease"></div>'
        for k in _LABEL
    )
    legend = "".join(
        f'<span style="color:{_COLOR[k]};font-weight:600">'
        f'{_ICON[k]} {counts.get(k,0)} {_LABEL[k]}</span>'
        for k in _LABEL
    )
    st.markdown(
        f'<div style="height:12px;display:flex;border-radius:6px;overflow:hidden;'
        f'background:#e5e7eb;margin:6px 0">{bar}</div>'
        f'<div style="display:flex;gap:18px;font-size:12px;margin-top:4px;flex-wrap:wrap">'
        f'{legend}</div>',
        unsafe_allow_html=True,
    )


def _sidebar_coverage_bar(counts: dict, total: int) -> None:
    if total == 0:
        return
    bar = "".join(
        f'<div style="background:{_COLOR[k]};width:{counts.get(k,0)/total*100:.1f}%"></div>'
        for k in _LABEL
    )
    st.markdown(
        f'<div style="height:8px;display:flex;border-radius:4px;overflow:hidden;'
        f'background:rgba(255,255,255,0.1);margin:4px 0">{bar}</div>'
        f'<p style="font-size:11px;color:#94a3b8;margin:2px 0">'
        f'{counts.get(CoverageLabel.STRONG,0)} strong · {counts.get(CoverageLabel.WEAK,0)} weak · '
        f'{counts.get(CoverageLabel.NONE,0)} missing</p>',
        unsafe_allow_html=True,
    )


def _evidence_card(card: EvidenceCard, req: Requirement | None) -> None:
    color = _COLOR.get(card.coverage_label, "#9ca3af")
    label = _LABEL.get(card.coverage_label, "")
    icon = _ICON.get(card.coverage_label, "—")
    req_text = req.text if req else card.requirement_id
    req_meta = f"{req.type} · {req.importance}" if req else ""

    badge = (
        f'<span style="background:{color};color:#fff;padding:2px 10px;'
        f'border-radius:12px;font-size:12px;font-weight:600;white-space:nowrap">'
        f'{icon} {label}</span>'
    )
    st.markdown(
        f'<div style="border-left:4px solid {color};padding:12px 16px;'
        f'margin:6px 0;border-radius:0 6px 6px 0;background:#fff;'
        f'box-shadow:0 1px 3px rgba(0,0,0,0.06)">'
        f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px">'
        f'<div><span style="font-weight:600;font-size:15px">{req_text}</span><br/>'
        f'<span style="font-size:12px;color:#9ca3af">{req_meta}</span></div>'
        f'<div>{badge}</div></div>'
        f'<div style="margin-top:8px;font-size:14px;color:#4b5563">{card.rationale}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )
    if card.quotes:
        with st.expander(f"  {len(card.quotes)} cited quote(s)", expanded=False):
            for q in card.quotes:
                locator = q.locator
                if isinstance(locator, TranscriptLocator):
                    ts = f" · {locator.timestamp_start}" if locator.timestamp_start else ""
                    source_line = f"Turn {locator.turn_index}{ts} · {locator.speaker}"
                else:
                    source_line = ""
                st.markdown(
                    f'<div style="border-left:3px solid #e5e7eb;padding:8px 14px;'
                    f'background:#f8fafc;border-radius:0 4px 4px 0;margin:4px 0">'
                    f'<span style="font-style:italic;color:#374151">"{q.quote}"</span><br/>'
                    f'<span style="font-size:11px;color:#9ca3af">{source_line}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )


def _question_card(index: int, q: dict[str, str]) -> None:
    st.markdown(
        f'<div style="border-left:4px solid #6366f1;padding:12px 16px;'
        f'margin:6px 0;border-radius:0 6px 6px 0;background:#fafafa;'
        f'box-shadow:0 1px 3px rgba(0,0,0,0.05)">'
        f'<div style="font-weight:600;font-size:15px;color:#1e293b">{index}. {q["question"]}</div>'
        f'<div style="font-size:12px;color:#6b7280;margin-top:4px">'
        f'Targets: <em>{q.get("requirement", "")}</em></div>'
        f'<div style="font-size:13px;color:#4b5563;margin-top:6px">{q.get("rationale", "")}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def _empty_state(icon: str, title: str, body: str) -> None:
    st.markdown(
        f'<div style="text-align:center;padding:3rem 1rem;color:#9ca3af">'
        f'<div style="font-size:3rem">{icon}</div>'
        f'<div style="font-size:18px;font-weight:600;color:#6b7280;margin:8px 0">{title}</div>'
        f'<div style="font-size:14px">{body}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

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
            "id": r.id,
            "order_index": r.order_index,
            "type": str(r.type),
            "importance": str(r.importance),
            "text": r.text,
            "normalized_query": r.normalized_query,
            "details": ", ".join(r.details),
        }
        for r in requirements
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
            details=[d.strip() for d in str(row.get("details", "")).split(",") if d.strip()],
        )
        for i, row in enumerate(rows, start=1)
    ]


def _chunks_to_rows(chunks: list[EvidenceChunk]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for chunk in chunks:
        locator = chunk.locator
        if isinstance(locator, TranscriptLocator):
            rows.append({"turn": locator.turn_index, "speaker": locator.speaker,
                         "timestamp": locator.timestamp_start, "text": chunk.text})
        else:
            rows.append({"turn": None, "speaker": None, "timestamp": None, "text": chunk.text})
    return rows


def _build_markdown(
    jd: JobDescription,
    cards: list[EvidenceCard],
    req_map: dict[str, Requirement],
    candidate_id: str,
    questions: list[dict[str, str]] | None = None,
) -> str:
    lines: list[str] = [
        "# Candidate Analysis Report", "",
        f"**Role:** {jd.title}" + (f" · {jd.company}" if jd.company else ""),
        f"**Candidate:** {candidate_id}",
        f"**Date:** {date.today()}", "",
        "## Coverage Summary", "",
        "| Requirement | Type | Importance | Coverage |",
        "|---|---|---|---|",
    ]
    for card in cards:
        req = req_map.get(card.requirement_id)
        lines.append(
            f"| {req.text if req else card.requirement_id} "
            f"| {str(req.type) if req else '—'} "
            f"| {str(req.importance) if req else '—'} "
            f"| {_ICON.get(card.coverage_label,'')} {_LABEL.get(card.coverage_label,'')} |"
        )
    lines += ["", "---", "", "## Detailed Evidence", ""]
    for card in cards:
        req = req_map.get(card.requirement_id)
        req_text = req.text if req else card.requirement_id
        lines += [
            f"### {req_text}",
            f"**Coverage:** {_ICON.get(card.coverage_label,'')} {_LABEL.get(card.coverage_label,'')}",
            "",
            card.rationale,
            "",
        ]
        if card.quotes:
            lines.append("**Evidence:**")
            for q in card.quotes:
                lines.append("")
                lines.append(f'> "{q.quote}"')
                if isinstance(q.locator, TranscriptLocator):
                    ts = f" · {q.locator.timestamp_start}" if q.locator.timestamp_start else ""
                    lines.append(f"> *— Turn {q.locator.turn_index}{ts}, {q.locator.speaker}*")
        lines.append("")

    if questions:
        lines += ["---", "", "## Suggested Follow-up Questions", ""]
        for i, q in enumerate(questions, 1):
            lines += [
                f"{i}. **{q['question']}**",
                f"   *Targets: {q.get('requirement', '')}*",
                f"   {q.get('rationale', '')}",
                "",
            ]

    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────────────────────
# CSS
# ──────────────────────────────────────────────────────────────────────────────

def _inject_css() -> None:
    st.markdown(
        """
        <style>
        /* ── Page background ── */
        .stApp { background: #f1f5f9; }
        .main .block-container { padding-top: 1.5rem; }

        /* ── Dark sidebar ── */
        section[data-testid="stSidebar"] > div:first-child {
            background: linear-gradient(180deg, #0f172a 0%, #1e293b 100%);
            padding: 1.25rem 1rem;
        }
        /* Sidebar text colour overrides */
        section[data-testid="stSidebar"] label,
        section[data-testid="stSidebar"] p,
        section[data-testid="stSidebar"] span,
        section[data-testid="stSidebar"] div {
            color: #e2e8f0;
        }
        section[data-testid="stSidebar"] .stButton > button {
            background: rgba(255,255,255,0.06);
            border: 1px solid rgba(255,255,255,0.12);
            color: #e2e8f0 !important;
            border-radius: 6px;
            font-size: 13px;
        }
        section[data-testid="stSidebar"] .stButton > button:hover {
            background: rgba(255,255,255,0.12);
            border-color: rgba(255,255,255,0.25);
        }
        section[data-testid="stSidebar"] .stButton > button[kind="primary"] {
            background: rgba(99,102,241,0.3);
            border-color: #6366f1;
            color: #c7d2fe !important;
            font-weight: 700;
        }

        /* ── Sidebar brand ── */
        .brand { display:flex; align-items:center; gap:10px; margin-bottom:4px; }
        .brand-icon { font-size:24px; }
        .brand-name { font-size:20px; font-weight:700; color:#f1f5f9 !important; }
        .brand-tagline { font-size:12px; color:#94a3b8 !important; margin:0 0 12px; line-height:1.5; }
        .sidebar-section-label {
            font-size:10px; font-weight:700; letter-spacing:1.5px;
            color:#64748b !important; margin:0 0 6px;
        }
        .sidebar-empty { font-size:13px; color:#64748b !important; font-style:italic; }
        .sidebar-divider { border-top:1px solid rgba(255,255,255,0.08); margin:12px 0; }
        .sidebar-db-path { font-size:10px; color:#475569 !important; margin-top:12px; font-family:monospace; }

        /* ── Status pills ── */
        .status-pill {
            display:inline-block; padding:4px 10px; border-radius:20px;
            font-size:11px; font-weight:600; margin-bottom:10px;
        }
        .status-ok { background:rgba(22,163,74,0.2); color:#4ade80 !important; border:1px solid rgba(22,163,74,0.3); }
        .status-warn { background:rgba(217,119,6,0.2); color:#fbbf24 !important; border:1px solid rgba(217,119,6,0.3); }

        /* ── Metric cards ── */
        .metric-card {
            background:white; border:1px solid #e2e8f0; border-radius:10px;
            padding:14px 18px; box-shadow:0 1px 3px rgba(0,0,0,0.04);
        }
        .metric-value { font-size:26px; font-weight:700; color:#0f172a; line-height:1.2; }
        .metric-label { font-size:12px; color:#9ca3af; margin-top:2px; }

        /* ── Analysis header ── */
        .analysis-header { font-size:14px; color:#475569; padding:6px 0; }
        .ah-role { font-weight:700; color:#1e293b; }
        .ah-sep { color:#d1d5db; margin:0 6px; }
        .ah-candidate, .ah-chunks, .ah-reqs { color:#64748b; }

        /* ── JD header ── */
        .jd-header { margin-bottom:10px; }
        .jd-title { font-size:16px; font-weight:700; color:#1e293b; display:block; }
        .jd-meta { font-size:12px; color:#9ca3af; }

        /* ── Tabs ── */
        [data-baseweb="tab-list"] { border-bottom:2px solid #e2e8f0; background:transparent; }
        [data-baseweb="tab"] { font-weight:600; font-size:14px; }
        [data-baseweb="tab-panel"] { padding-top:1.25rem; }

        /* ── Buttons ── */
        .stButton > button[kind="primary"] {
            background: #6366f1; border-color: #6366f1;
            border-radius: 8px; font-weight: 600;
        }
        .stButton > button[kind="primary"]:hover { background:#4f46e5; border-color:#4f46e5; }

        /* ── Expanders ── */
        [data-testid="stExpander"] { background:white; border:1px solid #e2e8f0; border-radius:8px; }
        </style>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
