from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import streamlit as st
import pandas as pd

# ──────────────────────────────────────────────────────────────────────────────
# PATH SETUP & IMPORTS
# ──────────────────────────────────────────────────────────────────────────────

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from recruiterassist.config import get_settings
from recruiterassist.domain.schemas import (
    CoverageLabel, EvidenceCard, EvidenceChunk, JobDescription,
    Requirement, RequirementImportance, RequirementType, TranscriptLocator
)
from recruiterassist.jd.library import JDLibrary
from recruiterassist.jd.parser import JDParser
from recruiterassist.sources.analyzer import EvidenceAnalyzer
from recruiterassist.sources.transcript import TranscriptSource
from recruiterassist.ui.pdf_report import generate_pdf

# ──────────────────────────────────────────────────────────────────────────────
# UI CONSTANTS & THEME
# ──────────────────────────────────────────────────────────────────────────────

SAMPLE_JD_PATH = ROOT / "data" / "samples" / "solidity_jd.md"
SAMPLE_TRANSCRIPT_PATH = ROOT / "data" / "samples" / "solidity_transcript.txt"

_COLOR = {
    CoverageLabel.STRONG: "#10b981",       # Emerald 500
    CoverageLabel.WEAK: "#f59e0b",         # Amber 500
    CoverageLabel.NONE: "#64748b",         # Slate 500
    CoverageLabel.CONTRADICTING: "#ef4444", # Red 500
}

_LABEL = {
    CoverageLabel.STRONG: "Strong Evidence",
    CoverageLabel.WEAK: "Weak Evidence",
    CoverageLabel.NONE: "No Evidence",
    CoverageLabel.CONTRADICTING: "Contradicting",
}

_ICON = {
    CoverageLabel.STRONG: "✅",
    CoverageLabel.WEAK: "⚠️",
    CoverageLabel.NONE: "⚪",
    CoverageLabel.CONTRADICTING: "❌",
}

# ──────────────────────────────────────────────────────────────────────────────
# MAIN ENTRY POINT
# ──────────────────────────────────────────────────────────────────────────────

def main() -> None:
    st.set_page_config(
        page_title="RecruiterAssist | AI Hiring Intelligence",
        layout="wide",
        page_icon="🎯",
        initial_sidebar_state="expanded",
    )
    _inject_css()

    settings = get_settings()
    library = _get_library(str(settings.db_path), settings.llm_available)
    roles = library.list_roles()

    # ── SIDEBAR NAVIGATION ────────────────────────────────────────────────
    with st.sidebar:
        st.markdown("""
            <div class='sidebar-logo'>
                <span style='font-size:32px'>🎯</span>
                <div class='logo-text'>
                    <div class='logo-main'>Recruiter<span style='color:#6366f1'>Assist</span></div>
                    <div class='logo-sub'>EVIDENCE-BASED HIRING</div>
                </div>
            </div>
        """, unsafe_allow_html=True)

        # LLM Status Indicator
        if settings.llm_available:
            st.markdown(f"""
                <div class='status-card status-ok'>
                    <div class='status-dot'></div>
                    <div><b>Claude Active</b><br><small>{settings.anthropic_model}</small></div>
                </div>
            """, unsafe_allow_html=True)
        else:
            st.markdown("""
                <div class='status-card status-err'>
                    <div class='status-dot'></div>
                    <div><b>LLM Offline</b><br><small>Check API Key</small></div>
                </div>
            """, unsafe_allow_html=True)

        st.markdown("<div class='sidebar-spacer'></div>", unsafe_allow_html=True)
        st.markdown("<p class='sidebar-label'>ACTIVE PROJECT</p>", unsafe_allow_html=True)

        # Handle Role Selection
        if not roles:
            st.info("No roles found. Add a JD to start.")
            selected_role_id = None
        else:
            role_map = {r.title: r.id for r in roles}
            
            # Persistent selection logic
            if "selected_role_id" not in st.session_state or st.session_state.selected_role_id not in [r.id for r in roles]:
                st.session_state.selected_role_id = roles[0].id

            current_title = next((r.title for r in roles if r.id == st.session_state.selected_role_id), roles[0].title)
            
            choice = st.selectbox("Role", options=list(role_map.keys()), 
                                 index=list(role_map.keys()).index(current_title),
                                 label_visibility="collapsed")
            
            if role_map[choice] != st.session_state.selected_role_id:
                st.session_state.selected_role_id = role_map[choice]
                st.session_state.pop("analysis_cards", None) # Reset analysis when role changes
                st.rerun()
            
            selected_role_id = st.session_state.selected_role_id

        # Quick Actions
        st.markdown("<div style='margin-top:12px'></div>", unsafe_allow_html=True)
        col_s1, col_s2 = st.columns(2)
        with col_s1:
            if st.button("➕ Seed", use_container_width=True, help="Load Sample Solidity JD"):
                _seed_sample_jd(library)
                st.rerun()
        with col_s2:
            if st.button("🗑️ Delete", use_container_width=True):
                if selected_role_id:
                    library.delete_role(selected_role_id)
                    st.session_state.pop("selected_role_id", None)
                    st.rerun()

    # ── HERO SECTION ─────────────────────────────────────────────────────
    selected_jd = library.get_role(selected_role_id) if selected_role_id else None

    if selected_jd:
        st.markdown(f"""
            <div class='hero-section'>
                <div style='display:flex; justify-content:space-between; align-items:center'>
                    <div>
                        <div class='hero-role-title'>{selected_jd.title}</div>
                        <div class='hero-meta'>{selected_jd.company or 'Internal Hiring'} &nbsp;•&nbsp; {len(selected_jd.requirements)} Core Requirements</div>
                    </div>
                    <div class='hero-badge'>ACTIVE SESSION</div>
                </div>
            </div>
        """, unsafe_allow_html=True)
    else:
        st.markdown("""
            <div class='hero-section' style='text-align:center; padding: 4rem 1rem;'>
                <div style='font-size:48px'>🎯</div>
                <h2>Ready to assist your hiring process.</h2>
                <p style='color:#64748b'>Select a job description from the sidebar or add a new one in the Management tab.</p>
            </div>
        """, unsafe_allow_html=True)

    # ── TABS ─────────────────────────────────────────────────────────────
    tab_dash, tab_jd, tab_trans, tab_hist = st.tabs([
        "📊 Dashboard", "📝 JD Management", "🎙️ Transcript", "📂 History"
    ])

    with tab_dash:
        _render_dashboard(selected_jd, settings)

    with tab_jd:
        _render_jd_tab(library, selected_jd)

    with tab_trans:
        _render_transcript_tab(settings)

    with tab_hist:
        _render_history_tab()

# ──────────────────────────────────────────────────────────────────────────────
# TAB: DASHBOARD
# ──────────────────────────────────────────────────────────────────────────────

def _render_dashboard(jd: JobDescription | None, settings: Any) -> None:
    if not jd:
        return

    chunks = st.session_state.get("transcript_chunks", [])
    cards = st.session_state.get("analysis_cards", [])
    candidate_id = st.session_state.get("candidate_id", "Candidate_01")

    # High Level Metrics
    m1, m2, m3, m4 = st.columns(4)
    with m1: _metric_card("Transcript Status", "Ready" if chunks else "Missing", "🎙️")
    with m2: _metric_card("JD Requirements", len(jd.requirements), "📋")
    with m3: 
        strong = sum(1 for c in cards if c.coverage_label == CoverageLabel.STRONG)
        _metric_card("Strong Evidence", f"{strong}/{len(cards)}" if cards else "—", "✅")
    with m4:
        risks = sum(1 for c in cards if c.coverage_label in [CoverageLabel.NONE, CoverageLabel.CONTRADICTING])
        _metric_card("Critical Gaps", risks if cards else "—", "⚠️")

    st.markdown("<br>", unsafe_allow_html=True)

    col_main, col_side = st.columns([2, 1], gap="large")

    with col_main:
        st.markdown("### 🧠 Evidence Analysis")
        if not chunks:
            st.info("Please go to the **Transcript** tab to upload and extract interview data.")
        elif not settings.llm_available:
            st.error("Intelligence is offline. Set `ANTHROPIC_API_KEY` to run analysis.")
        else:
            if st.button("🚀 Run Claude Intelligence Analysis", type="primary", use_container_width=True):
                _run_analysis_logic(jd, chunks, candidate_id)

            if cards:
                req_map = {r.id: r for r in jd.requirements}
                # Display bar
                counts = {k: sum(1 for c in cards if c.coverage_label == k) for k in _LABEL}
                _render_coverage_bar(counts, len(cards))
                
                # Sort and display cards
                must_haves = [c for c in cards if req_map.get(c.requirement_id).importance == RequirementImportance.MUST_HAVE]
                nice_haves = [c for c in cards if req_map.get(c.requirement_id).importance != RequirementImportance.MUST_HAVE]

                st.markdown("#### 🔴 Required (Must-Have)")
                for card in must_haves:
                    _render_evidence_card(card, req_map.get(card.requirement_id))
                
                if nice_haves:
                    with st.expander(f"Preferred Requirements ({len(nice_haves)})"):
                        for card in nice_haves:
                            _render_evidence_card(card, req_map.get(card.requirement_id))

    with col_side:
        st.markdown("### 📋 Interview Guide")
        if not cards:
            st.caption("Results will appear here after analysis.")
        else:
            if st.button("✨ Generate Follow-up Questions", use_container_width=True):
                _run_question_gen(jd, cards)
            
            questions = st.session_state.get("interview_questions", [])
            for i, q in enumerate(questions):
                st.markdown(f"""
                    <div class='question-box'>
                        <div class='q-text'>Q{i+1}: {q['question']}</div>
                        <div class='q-meta'>Target: {q.get('requirement', 'General')}</div>
                    </div>
                """, unsafe_allow_html=True)
            
            st.markdown("<br>### 📤 Export Report", unsafe_allow_html=True)
            _render_exports(jd, cards, candidate_id)

# ──────────────────────────────────────────────────────────────────────────────
# TAB: JD MANAGEMENT
# ──────────────────────────────────────────────────────────────────────────────

def _render_jd_tab(library: JDLibrary, selected_jd: JobDescription | None) -> None:
    col_add, col_edit = st.columns([1, 1.5], gap="large")

    with col_add:
        st.markdown("### Add New Role")
        uploaded = st.file_uploader("Upload JD (.md, .txt)", type=["md", "txt"])
        
        with st.form("jd_form"):
            t_title = st.text_input("Title (Optional)")
            t_comp = st.text_input("Company (Optional)")
            t_raw = st.text_area("Paste JD Text", height=250)
            if uploaded:
                t_raw = uploaded.read().decode("utf-8")
            
            if st.form_submit_button("Parse & Save", type="primary", use_container_width=True):
                if t_raw.strip():
                    new_jd = library.add_from_text(t_raw, title=t_title or None, company=t_comp or None)
                    st.session_state.selected_role_id = new_jd.id
                    st.success(f"Saved {new_jd.title}")
                    st.rerun()

    with col_edit:
        st.markdown("### Requirement Editor")
        if not selected_jd:
            st.caption("Select a role to edit requirements.")
            return

        rows = _requirements_to_rows(selected_jd.requirements)
        edited = st.data_editor(rows, use_container_width=True, num_rows="fixed", hide_index=True,
                               column_config={
                                   "type": st.column_config.SelectboxColumn("Type", options=[v.value for v in RequirementType]),
                                   "importance": st.column_config.SelectboxColumn("Importance", options=[v.value for v in RequirementImportance]),
                                   "text": st.column_config.TextColumn("Requirement", width="large")
                               })
        
        if st.button("Save Changes", use_container_width=True):
            new_reqs = _rows_to_requirements(selected_jd.id, edited)
            library.replace_requirements(selected_jd.id, new_reqs)
            st.toast("Requirements updated!", icon="💾")
            st.rerun()

# ──────────────────────────────────────────────────────────────────────────────
# TAB: TRANSCRIPT
# ──────────────────────────────────────────────────────────────────────────────

def _render_transcript_tab(settings: Any) -> None:
    st.markdown("### Interview Data")
    
    c1, c2 = st.columns(2)
    with c1:
        cand_id = st.text_input("Candidate Name/ID", value=st.session_state.get("candidate_id", "Candidate_001"))
    with c2:
        speakers = st.text_input("Candidate Speaker Labels", value="Candidate, Interviewee, Applicant")

    uploaded = st.file_uploader("Upload Interview Transcript", type=["txt", "md"])
    raw_text = ""
    if uploaded:
        raw_text = uploaded.read().decode("utf-8")
    elif SAMPLE_TRANSCRIPT_PATH.exists():
        raw_text = SAMPLE_TRANSCRIPT_PATH.read_text(encoding="utf-8")

    transcript = st.text_area("Transcript Content", value=raw_text, height=300)

    if st.button("🔨 Extract Evidence Chunks", type="primary", use_container_width=True):
        source = TranscriptSource(text=transcript, source_id="upload", 
                                  candidate_speakers=[s.strip() for s in speakers.split(",")])
        turns = source.parse_turns()
        chunks = source.extract(candidate_id=cand_id)
        
        st.session_state.update({
            "transcript_chunks": chunks,
            "candidate_id": cand_id,
            "transcript_turns_count": len(turns)
        })
        st.success(f"Extracted {len(chunks)} chunks.")
        st.rerun()

    if st.session_state.get("transcript_chunks"):
        st.dataframe(_chunks_to_rows(st.session_state.transcript_chunks), use_container_width=True)

# ──────────────────────────────────────────────────────────────────────────────
# TAB: HISTORY
# ──────────────────────────────────────────────────────────────────────────────

def _render_history_tab() -> None:
    history = st.session_state.get("analysis_history", [])
    if not history:
        st.info("No past analyses found in this session.")
        return

    for i, run in enumerate(history):
        with st.expander(f"{run['timestamp']} — {run['jd_title']} ({run['candidate_id']})"):
            counts = {k: sum(1 for c in run['cards'] if c.coverage_label == k) for k in _LABEL}
            _render_coverage_bar(counts, len(run['cards']))
            if st.button("Restore this session", key=f"restore_{i}"):
                st.session_state.update({
                    "analysis_cards": run['cards'],
                    "selected_role_id": run['jd_id'],
                    "candidate_id": run['candidate_id']
                })
                st.rerun()

# ──────────────────────────────────────────────────────────────────────────────
# UI HELPERS & CSS
# ──────────────────────────────────────────────────────────────────────────────

def _metric_card(title: str, value: Any, icon: str):
    st.markdown(f"""
        <div class='metric-card'>
            <div class='metric-icon'>{icon}</div>
            <div class='metric-value'>{value}</div>
            <div class='metric-label'>{title}</div>
        </div>
    """, unsafe_allow_html=True)

def _render_evidence_card(card: EvidenceCard, req: Requirement | None):
    color = _COLOR.get(card.coverage_label, "#64748b")
    st.markdown(f"""
        <div class='evidence-card' style='border-left: 5px solid {color}'>
            <div style='display:flex; justify-content:space-between; align-items:start'>
                <div class='ev-req-title'>{req.text if req else card.requirement_id}</div>
                <div class='ev-badge' style='background:{color}20; color:{color}; border:1px solid {color}40'>
                    {_LABEL.get(card.coverage_label).upper()}
                </div>
            </div>
            <div class='ev-rationale'>{card.rationale}</div>
        </div>
    """, unsafe_allow_html=True)

def _render_coverage_bar(counts, total):
    if total == 0: return
    bar_html = "<div class='coverage-container'>"
    for k in _LABEL:
        pct = (counts.get(k, 0) / total) * 100
        if pct > 0:
            bar_html += f"<div style='width:{pct}%; background:{_COLOR[k]}'></div>"
    bar_html += "</div>"
    st.markdown(bar_html, unsafe_allow_html=True)

def _render_exports(jd, cards, cand_id):
    req_map = {r.id: r for r in jd.requirements}
    try:
        pdf_bytes = generate_pdf(jd, cards, req_map, cand_id)
        st.download_button("📥 Download PDF Scorecard", pdf_bytes, file_name=f"Scorecard_{cand_id}.pdf", use_container_width=True, type="primary")
    except:
        st.error("PDF engine error.")

# ──────────────────────────────────────────────────────────────────────────────
# LOGIC & DATA HELPERS
# ──────────────────────────────────────────────────────────────────────────────

def _run_analysis_logic(jd, chunks, cand_id):
    analyzer = EvidenceAnalyzer()
    with st.spinner("Analyzing candidate evidence..."):
        cards = analyzer.analyze(jd.requirements, chunks, cand_id)
        st.session_state.analysis_cards = cards
        # Save to history
        hist = st.session_state.get("analysis_history", [])
        hist.insert(0, {
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "jd_id": jd.id,
            "jd_title": jd.title,
            "candidate_id": cand_id,
            "cards": cards
        })
        st.session_state.analysis_history = hist[:10]
        st.rerun()

def _run_question_gen(jd, cards):
    analyzer = EvidenceAnalyzer()
    with st.spinner("Generating questions..."):
        st.session_state.interview_questions = analyzer.generate_questions(jd.requirements, cards)
        st.rerun()

def _requirements_to_rows(reqs):
    return [{"type": r.type, "importance": r.importance, "text": r.text, "id": r.id} for r in reqs]

def _rows_to_requirements(jd_id, rows):
    return [Requirement(id=r.get("id", f"req_{i}"), jd_id=jd_id, text=r["text"], 
                        type=r["type"], importance=r["importance"], order_index=i) 
            for i, r in enumerate(rows)]

def _chunks_to_rows(chunks):
    return [{"Speaker": getattr(c.locator, 'speaker', 'N/A'), "Text": c.text} for c in chunks]

@st.cache_resource
def _get_library(db_path: str, llm_available: bool) -> JDLibrary:
    return JDLibrary(db_path, parser=JDParser(use_llm=llm_available or None))

def _seed_sample_jd(library):
    if SAMPLE_JD_PATH.exists():
        library.add_from_text(SAMPLE_JD_PATH.read_text(), jd_id="sample_solidity")
    st.session_state.selected_role_id = "sample_solidity"

# ──────────────────────────────────────────────────────────────────────────────
# CSS: MODERN SAAS STYLE WITH HIGH CONTRAST SIDEBAR
# ──────────────────────────────────────────────────────────────────────────────

def _inject_css():
    st.markdown("""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&display=swap');
        
        :root {
            --sidebar-bg: #0f172a;
            --main-bg: #f8fafc;
            --accent: #6366f1;
        }

        html, body, [class*="st-"] { font-family: 'Inter', sans-serif; }

        /* App Background */
        .stApp { background-color: var(--main-bg); }

        /* Sidebar - Force Dark/High Contrast */
        [data-testid="stSidebar"] {
            background-color: var(--sidebar-bg);
            color: #ffffff !important;
        }
        [data-testid="stSidebar"] .stMarkdown p, [data-testid="stSidebar"] label {
            color: #f1f5f9 !important;
            font-weight: 600;
        }
        
        .sidebar-logo { display: flex; align-items: center; gap: 12px; margin-bottom: 2rem; }
        .logo-main { font-weight: 800; font-size: 1.25rem; color: #fff; letter-spacing: -0.5px; }
        .logo-sub { font-size: 0.65rem; color: #64748b; font-weight: 700; letter-spacing: 1px; }
        
        .status-card {
            padding: 12px; border-radius: 8px; display: flex; align-items: center; gap: 10px; font-size: 0.8rem;
        }
        .status-ok { background: rgba(16, 185, 129, 0.1); border: 1px solid rgba(16, 185, 129, 0.2); color: #10b981; }
        .status-err { background: rgba(239, 68, 68, 0.1); border: 1px solid rgba(239, 68, 68, 0.2); color: #ef4444; }
        .status-dot { width: 8px; height: 8px; border-radius: 50%; background: currentColor; }
        
        .sidebar-label { font-size: 0.7rem; font-weight: 800; color: #475569 !important; letter-spacing: 1.2px; margin: 1.5rem 0 0.5rem; }

        /* Hero Section */
        .hero-section {
            background: white; padding: 2rem; border-radius: 16px; border: 1px solid #e2e8f0;
            box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05); margin-bottom: 2rem;
        }
        .hero-role-title { font-size: 1.75rem; font-weight: 800; color: #0f172a; }
        .hero-meta { color: #64748b; font-weight: 500; margin-top: 4px; }
        .hero-badge { background: #e0e7ff; color: #4338ca; padding: 6px 12px; border-radius: 20px; font-size: 0.7rem; font-weight: 800; }

        /* Metric Cards */
        .metric-card {
            background: white; border: 1px solid #e2e8f0; padding: 1.5rem; border-radius: 16px; text-align: center;
        }
        .metric-value { font-size: 1.5rem; font-weight: 800; color: #0f172a; margin: 8px 0; }
        .metric-label { font-size: 0.7rem; font-weight: 700; color: #94a3b8; text-transform: uppercase; }

        /* Evidence Cards */
        .evidence-card { background: white; padding: 1.25rem; border-radius: 12px; border: 1px solid #e2e8f0; margin-bottom: 1rem; }
        .ev-req-title { font-weight: 700; color: #1e293b; }
        .ev-rationale { color: #475569; font-size: 0.9rem; margin-top: 8px; line-height: 1.5; }
        .ev-badge { font-size: 0.65rem; font-weight: 800; padding: 4px 10px; border-radius: 6px; }

        /* Coverage Bar */
        .coverage-container {
            display: flex; height: 8px; border-radius: 10px; overflow: hidden; background: #e2e8f0; margin: 1rem 0;
        }

        /* Question Box */
        .question-box {
            background: #f5f3ff; border-left: 4px solid var(--accent); padding: 1rem; border-radius: 8px; margin-bottom: 0.75rem;
        }
        .q-text { font-weight: 700; color: #4338ca; font-size: 0.85rem; }
        .q-meta { font-size: 0.7rem; color: #6366f1; font-weight: 600; margin-top: 4px; }

        /* Tabs */
        .stTabs [data-baseweb="tab-list"] { gap: 2rem; }
        .stTabs [data-baseweb="tab"] { color: #94a3b8; font-weight: 700; border: none; }
        .stTabs [data-baseweb="tab--active"] { color: var(--accent) !important; }
        </style>
    """, unsafe_allow_html=True)

if __name__ == "__main__":
    main()