# CLAUDE.md – Prior Authorization AI Review

Read this file fully before writing any code. Then read `docs/ARCHITECTURE.md`.
The task you are working on is defined in `docs/TASKS.md`.

## What this project is
A take-home assignment (Harel, AI Engineer). The system receives the medical
documents of one prior-authorization request (robotic-assisted transbronchial
lung biopsy), extracts the relevant facts, checks them, and returns
`APPROVE` or `MANUAL_REVIEW` with a reason, in the exact JSON schema of the
assignment. Assignment summary and expected output: `docs/ASSIGNMENT.md`.
Ground truth for the sample case: `docs/CASE_ANALYSIS.md`.

## Core principle (do not violate)
**The LLM extracts and explains. Deterministic code decides.**
- No LLM call may produce or change `recommendation.status`.
- Missing or uncertain data → `MANUAL_REVIEW`. Never auto-approve on a guess.
- There is no DENY path (out of scope per assignment).

## Commands
Always use the project virtualenv (`.venv/bin/...`); it is created in Task 0.
```bash
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q                         # all tests, no network needed
.venv/bin/ruff check . && .venv/bin/ruff format --check .   # lint
.venv/bin/python -m pa_review data/case_PA-2025-847291 --out output/output.json   # CLI
.venv/bin/streamlit run app/streamlit_app.py          # demo UI
```
`ANTHROPIC_API_KEY` in `.env` enables LLM mode; without it the rules extractor
and template explainer are used automatically.

## Layout
```
pa_review/
  models.py          # domain contract (Pydantic) – the only data passed between stages
  config.py          # Settings + clinical thresholds (single source of truth)
  ingestion.py       # PDF -> text -> Document (with doc_type)
  extraction/
    base.py          # Extractor Protocol
    rules.py         # RulesExtractor (regex, offline)
    llm.py           # LLMExtractor (Claude tool-use, structured output)
    grounding.py     # verifies LLM evidence quotes exist in the source text
  llm_client.py      # thin adapter over the Anthropic SDK (injectable, fakeable)
  consolidation.py   # list[DocExtraction] -> CaseFacts (source-priority rules)
  consistency.py     # cross-document checks -> list[Flag]
  criteria.py        # approval criteria (one class per criterion)
  decision.py        # DecisionEngine: criteria + flags -> Decision
  explanation.py     # Explainer Protocol: TemplateExplainer, LLMExplainer
  report.py          # CaseReport + required-JSON serialisation
  pipeline.py        # orchestration + factory (dependency injection)
  __main__.py        # CLI
app/streamlit_app.py # demo UI (thin: calls pipeline only)
tests/unit/          # one test file per module
tests/integration/   # full pipeline on the sample case (golden output)
```

## Coding rules
- Python 3.10+, full type hints, Pydantic v2. No global mutable state.
- Each module has one responsibility. Stages talk only through `models.py` types.
- Depend on Protocols, not concrete classes (Extractor, Explainer, LLMClient).
  Concrete choices are made only in `pipeline.build_pipeline()`.
- New criterion or consistency check = new class + register it in the list.
  Do not add `if` branches inside the engine (Open/Closed).
- Clinical thresholds live only in `config.py`, never as magic numbers.
- Functions small and pure where possible; no I/O outside ingestion, llm_client,
  CLI and UI.
- Errors: raise specific exceptions (`ExtractionError`, `LLMError`); the pipeline
  catches LLM failures and falls back to the rules extractor / template explainer,
  recording the fallback in `audit`.
- Never log full document text or PHI. Log field names and statuses only.
- Never read, print or echo `.env` or the API key; code reads it only via `config.Settings`.
- Docstrings on public classes/functions: what + why, not how.
- All code, comments, docs and commit messages in English.

## Testing rules
- Every task ends with `pytest -q` green and `ruff check .` clean.
- Unit tests build `CaseFacts` / `DocExtraction` by hand – they do not need PDFs.
- LLM code is tested with a `FakeLLMClient`; tests must never call the network.
- Each criterion and each consistency check: at least one PASS and one FAIL/UNKNOWN test.
- Integration test: the sample case must produce exactly the expected values in
  `docs/CASE_ANALYSIS.md` and `status == APPROVE`.
- Negative scenarios (mutate the sample facts): MRN mismatch, INR 2.0,
  no tissue-sampling recommendation, missing Lung-RADS → all `MANUAL_REVIEW`.

## Working agreement for Claude Code
- Do only the task you were given. If you see a needed change elsewhere, list it
  at the end of your answer instead of doing it.
- If you make a design decision not covered in `docs/DECISIONS.md`, add a short
  ADR entry there (context, decision, alternatives, consequences).
- At the end of each task, append a 3–5 line entry to `docs/PROGRESS.md`:
  what was built, why, and anything left open.
- When tests and lint are green, commit once per task with a Conventional
  Commit message, e.g. `feat(extraction): rules extractor (task 2)`. Never commit
  `.env` or `.venv/`. Do not push.
