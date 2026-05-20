<div align="center">

# 🔍 RecruiterAssist

### AI-powered, evidence-based hiring decision support

![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![Claude](https://img.shields.io/badge/AI-Claude%20Sonnet-f97316?logo=anthropic&logoColor=white)
![SQLite](https://img.shields.io/badge/DB-SQLite-003B57?logo=sqlite&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

**RecruiterAssist turns free-text job descriptions and raw interview transcripts into per-requirement evidence cards with direct citations — helping recruiters make faster, fairer, and fully auditable hiring decisions.**

No hire/no-hire automation. No learned rankings from past decisions.  
Every conclusion is traceable to a specific quote.

[Quick Start](#quick-start) · [Features](#features) · [Architecture](#architecture) · [Configuration](#configuration) · [User Guide](#user-guide)

</div>

---

## Why RecruiterAssist?

Most hiring tools either automate the decision (losing auditability) or leave all synthesis work to the recruiter (slow and inconsistent). RecruiterAssist sits in the middle: it does the evidence-gathering and labelling work, but **the hiring decision stays with you**.

| Without RecruiterAssist | With RecruiterAssist |
|---|---|
| Manually re-reading a 60-min transcript for each requirement | Claude scans all evidence and grades each requirement in seconds |
| "I remember they mentioned Foundry..." | Direct verbatim quote with turn index and timestamp |
| Inconsistent standards between interviewers | Shared, explicit requirement definitions stored per role |
| Can't explain why someone was screened out | Full evidence card for every requirement, downloadable as PDF |

---

## Features

### 📋 Job Description Management
- **LLM + heuristic parsing** — paste or upload a JD (`.md`, `.txt`) and get structured requirements in seconds; Claude extracts requirement type and importance automatically
- **Editable requirements table** — adjust type, importance, and retrieval queries inline with live data editor
- **SQLite-backed library** — roles persist locally between sessions; add, edit, and delete anytime
- **File upload** — drag and drop a JD file or paste directly

### 🎙 Candidate Evidence
- **Transcript ingestion** — upload an interview transcript or paste it; the parser extracts candidate-only turns, strips filler words, normalises speaker labels, and splits long answers into retrievable chunks
- **Speaker attribution** — each evidence chunk carries a turn index, speaker name, and timestamp for full traceability
- **Multi-speaker support** — configure any combination of candidate speaker labels (e.g. "Candidate, Maya, Interviewee")

### 🧠 AI Analysis
- **Per-requirement grading** — Claude reads all evidence and grades every requirement with one of four labels
- **Verbatim citations** — each card includes direct quotes from the transcript with turn number and timestamp
- **Stacked coverage bar** — visual snapshot of strong/weak/missing/contradicting distribution
- **Filter and sort** — filter cards by coverage label; sort by requirement order or gap priority

| Coverage Label | Meaning |
|---|---|
| ✅ **Strong** | Candidate demonstrates the requirement with specific examples, named tools, or measurable depth |
| ⚠️ **Weak** | Candidate mentions the topic but without specifics, depth, or concrete examples |
| — **No Evidence** | The topic does not appear meaningfully in the candidate's answers |
| ❌ **Contradicting** | Candidate explicitly lacks the skill or states something that contradicts the requirement |

### 💬 Follow-up Question Generator
- **Gap-driven questions** — after analysis, one click generates targeted follow-up interview questions for every weak or missing requirement
- **Behavioral framing** — questions are concrete and demonstrative, not yes/no

### 📄 Reports & Export
- **Markdown report** — full analysis with coverage table, per-requirement detail, and evidence quotes
- **PDF scorecard** — professional PDF with cover header, summary table, requirement checklist, detailed evidence, and follow-up questions
- **Analysis history** — every run is saved in-session and viewable in the History tab

---

## Architecture

```mermaid
flowchart LR
  JD["Free-text JD\n(.md / .txt)"] --> Parser["JD Parser\nLLM + heuristic fallback"]
  Parser --> Req[("SQLite JD Library\nStructured Requirements")]
  Req --> Assess

  Transcript["Interview Transcript"] --> Source["TranscriptSource\nSpeaker attribution\nChunk extraction"]
  Source --> Chunks["Evidence Chunks\nwith locators"]
  Chunks --> Assess["EvidenceAnalyzer\nClaude Sonnet"]

  Assess --> Cards["Per-requirement\nEvidence Cards"]
  Cards --> UI["Streamlit UI\nCoverage bar · Filters · Cards"]
  Cards --> Questions["Follow-up\nQuestion Generator"]
  Cards --> Export["Markdown + PDF\nScorecard Export"]
```

### Project layout

```
ai-saas/
├── data/
│   ├── samples/
│   │   ├── solidity_jd.md          Sample Solidity/Ethereum job description
│   │   └── solidity_transcript.txt  Sample interview transcript
│   └── recruiterassist.sqlite       SQLite database (auto-created)
├── scripts/
│   ├── parse_sample_jd.py           CLI: parse and store a JD
│   └── ingest_sample_transcript.py  CLI: extract and print evidence chunks
├── src/recruiterassist/
│   ├── config.py                    Settings, dotenv, API key validation
│   ├── domain/schemas.py            Pydantic models (all data structures)
│   ├── db/
│   │   ├── schema.sql               SQLite schema
│   │   └── repository.py            JDRepository — all DB operations
│   ├── jd/
│   │   ├── library.py               JDLibrary service layer
│   │   ├── parser.py                JDParser (LLM → heuristic fallback)
│   │   └── prompts.py               JD parsing system prompt
│   ├── sources/
│   │   ├── transcript.py            TranscriptSource — evidence extraction
│   │   └── analyzer.py              EvidenceAnalyzer + question generator
│   └── ui/
│       ├── streamlit_app.py         Full Streamlit frontend
│       └── pdf_report.py            ReportLab PDF generator
├── .env.example                     Environment variable template
├── requirements.txt                 Python dependencies
└── README.md
```

---

## Quick Start

### 1. Clone and install

```bash
git clone <repo-url>
cd ai-saas
pip install -r requirements.txt
```

### 2. Configure your API key

```bash
cp .env.example .env
```

Open `.env` and set:
```
ANTHROPIC_API_KEY=sk-ant-...
```

> **No API key?** The app still runs — JD parsing falls back to heuristics, and the Analysis tab shows a configuration prompt. All other features work normally.

### 3. Run the app

```bash
streamlit run src/recruiterassist/ui/streamlit_app.py
```

Open [http://localhost:8501](http://localhost:8501) in your browser.

### 4. Try the sample data

Click **⊕ Seed sample JD** in the sidebar to load a Senior Solidity/Ethereum Developer role with fully structured requirements. The sample interview transcript is pre-loaded in the Transcript tab — click **Extract evidence chunks**, then go to Analysis and click **Run Analysis**.

---

## User Guide

### Typical workflow

```
1. Add role          →  JD Library tab: paste or upload JD → Parse & Save
2. Review & edit     →  Adjust requirement types, importance, retrieval queries
3. Load transcript   →  Transcript tab: upload or paste → Extract evidence chunks
4. Run analysis      →  Analysis tab: Run Analysis → wait for Claude to grade requirements
5. Review gaps       →  Filter by "No Evidence" or "Weak" → Generate follow-up questions
6. Export            →  Download Markdown or PDF scorecard
```

### Understanding evidence cards

Each requirement gets one card showing:
- The **coverage label** (Strong / Weak / No Evidence / Contradicting)
- A **rationale** — 1-2 sentences explaining the assessment
- **Verbatim quotes** with turn index, timestamp, and speaker name

Cards can be filtered by label and sorted either by requirement order or gap priority (contradicting first, then missing, then weak, then strong).

### Generating follow-up questions

After running analysis, click **Generate questions for N gap(s)** in the Analysis tab. Claude returns 1-2 targeted questions per gap, each framed behaviorally or demonstratively. Questions appear in the PDF export automatically.

### Managing roles

Roles are listed in the sidebar. Click a role name to select it; click **✕** to delete (with confirmation). The delete cascades to all stored requirements. Past analyses remain in session history until the page is refreshed.

---

## Configuration

All settings are read from environment variables (`.env` is loaded automatically at startup):

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Required for LLM parsing and evidence analysis |
| `ANTHROPIC_MODEL` | `claude-sonnet-4-6` | Claude model ID |
| `RECRUITERASSIST_DB_PATH` | `data/recruiterassist.sqlite` | SQLite database file path |
| `RECRUITERASSIST_CHROMA_DIR` | `data/chroma` | ChromaDB vector store directory (future) |
| `EMBEDDING_PROVIDER` | `sentence-transformers` | Embedding backend |
| `SENTENCE_TRANSFORMERS_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Local embedding model |

---

## CLI Scripts

Useful for debugging or scripted ingestion without the UI:

```bash
# Parse a JD and print structured requirements
python scripts/parse_sample_jd.py

# Extract candidate evidence chunks from a transcript
python scripts/ingest_sample_transcript.py
```

---

## Roadmap

- [ ] **Resume extraction** — PDF/DOCX → evidence chunks graded against requirements
- [ ] **ChromaDB semantic retrieval** — embed requirements + chunks, retrieve top-k before sending to Claude (reduces token cost for long transcripts)
- [ ] **Persistent candidate history** — SQLite storage for analysis runs across browser sessions
- [ ] **Multi-candidate comparison** — side-by-side coverage heatmap for a role
- [ ] **Configurable evidence filter** — replace hardcoded blockchain terms in scheduling-chatter detection with a domain-agnostic approach
- [ ] **Tests** — unit tests for `JDParser` (heuristic path) and `JDRepository` (`:memory:` SQLite)

---

## Philosophy

**Auditability over automation.** Every coverage label can be traced to a specific quote. There is no opaque score that candidates are ranked against.

**No inherited bias.** The system does not learn from previous hiring decisions. Historical patterns of who was hired or rejected do not influence future assessments.

**Recruiter authority.** RecruiterAssist surfaces evidence and labels it. The hiring decision belongs to the recruiter, not the model.

---

## License

MIT
