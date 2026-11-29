# Progress log

One entry per task: what was built, why, open points.

## Task 0 – Project setup (done together, before coding)
- Wrote CLAUDE.md, ARCHITECTURE, DECISIONS (ADR-001…011), CASE_ANALYSIS, TASKS.
- Defined the domain contract in `pa_review/models.py` so every stage has a fixed interface.
- Key choice: LLM extracts/explains, deterministic rules decide; unknown → MANUAL_REVIEW.
- Open: API key not yet available → rules mode first, LLM path in task 6.

## Task 0 – Environment setup
- Python 3.13.2; pydantic 2.14.4, anthropic 2.14.0, pdfplumber 0.11.11. Git initialised (branch `main`), `setup/` removed, `.venv` and `.env` created (key empty). Sanity checks pass (pytest exit 5 = no tests yet).
