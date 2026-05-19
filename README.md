# RecruiterAssist

RecruiterAssist is a requirement-driven RAG tool for recruiters. It maps candidate evidence against job-description requirements and cites the underlying material for each requirement.

It is a decision-support tool, not an automated screener. It does not make hire/no-hire decisions, and it does not learn rankings from previous recruiter choices. That is deliberate: the system is designed for auditability, transparent review, and avoiding inherited bias from historical hiring decisions. Candidate lists may be sorted by an absolute JD-coverage score computed from the selected JD's requirements, but never by a learned relative ranking.

## Architecture

```mermaid
flowchart LR
  JD[Free-text JD] --> Parser[JD Parser]
  Parser --> Req[(SQLite JD Library<br/>Structured Requirements)]
  Req --> Retrieval[Per-requirement Retrieval]
  Sources[Candidate Sources<br/>Transcript / Resume / Code] --> Chunks[Evidence Chunks]
  Chunks --> Store[(Chroma + Keyword Index)]
  Store --> Retrieval
  Retrieval --> Assess[LLM Evidence Assessment<br/>Anthropic API]
  Assess --> Cards[Per-requirement Evidence Cards]
  Cards --> Score[Transparent Coverage Score]
  Cards --> Report[Markdown/PDF Report]
```

## Current Build Step

Steps 2 and 3 are implemented:

- SQLite JD library for saved JDs and editable structured requirements.
- JD parser that converts free-text JDs into discrete requirements.
- Requirement tagging by type and importance.
- Compound requirement handling, including keeping DeFi protocol lists as one requirement with detail sub-items.
- Sample Solidity Ethereum Developer JD for immediate verification.
- Transcript ingester with speaker attribution and candidate-only evidence extraction.
- Sample Solidity interview transcript for immediate verification.

Upcoming steps will add requirement-driven retrieval, assessment, scoring, evaluation, UI, resume ingestion, and code-sample ingestion.

## Run The Sample Parser

```bash
python scripts/parse_sample_jd.py
```

This reads `data/samples/solidity_jd.md`, stores the parsed JD in `data/recruiterassist.sqlite`, and prints the structured requirements.

## Run The Sample Transcript Ingester

```bash
python scripts/ingest_sample_transcript.py
```

This reads `data/samples/solidity_transcript.txt` and prints candidate-only evidence chunks. Interviewer and recruiter turns are parsed for turn indexing but are not emitted as evidence.

## Run The Frontend

```bash
streamlit run src/recruiterassist/ui/streamlit_app.py
```

The frontend currently supports JD library management, editable parsed requirements, and candidate-only transcript evidence extraction. Retrieval, evidence assessment, scoring, and reports are intentionally not mocked; those are the next backend steps.
