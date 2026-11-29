# Prior Authorization AI Review

AI-assisted review of a prior-authorization request for a robotic-assisted
transbronchial lung biopsy. Reads the medical documents, extracts the key
facts, checks them, and returns `APPROVE` or `MANUAL_REVIEW` with a reason.

> Work in progress – this README is completed in Task 8 (`docs/TASKS.md`).

## Quick start
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # optional: add ANTHROPIC_API_KEY for LLM mode
python -m pa_review data/case_PA-2025-847291 --out output/output.json
streamlit run app/streamlit_app.py
pytest -q
```

## Documentation
- `docs/ARCHITECTURE.md` – pipeline, patterns, rules
- `docs/DECISIONS.md` – why it is built this way
- `docs/CASE_ANALYSIS.md` – manual analysis of the sample case
