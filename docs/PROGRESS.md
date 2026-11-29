# Progress log

One entry per task: what was built, why, open points.

## Planning – project setup (done together, before coding)
- Wrote CLAUDE.md, ARCHITECTURE, DECISIONS (ADR-001…011), CASE_ANALYSIS, TASKS.
- Defined the domain contract in `pa_review/models.py` so every stage has a fixed interface.
- Key choice: LLM extracts/explains, deterministic rules decide; unknown → MANUAL_REVIEW.
- Open: API key not yet available → rules mode first, LLM path in task 6.

## Task 0 – Environment setup
- Python 3.13.2; pydantic 2.14.4, anthropic 2.14.0, pdfplumber 0.11.11. Git initialised (branch `main`), `setup/` removed, `.venv` and `.env` created (key empty). Sanity checks pass (pytest exit 5 = no tests yet).

## Task 1 – Config and ingestion
- `config.py` (frozen `Settings`, `Thresholds`, `THRESHOLDS` constant), `errors.py`, `ingestion.py` (`load_folder`, `load_files`, `classify`) with 16 unit tests.
- Header-only classification (ADR-012): body text of notes mentions every other doc type.
- Corrupt/missing PDFs raise `IngestionError` (no file content in messages, PHI rule); `~$*` temp files skipped.
- Open: `PA_MAX_TOKENS` / `PA_LLM_TIMEOUT_S` env names are my addition; `.env.example` not updated.

## Task 2 – Rules extractor
- `normalize.py` (dates, names, lobes, age), `extraction/base.py` (Extractor Protocol), `extraction/rules.py` (`RulesExtractor`); 36 new tests (52 total).
- All field groups run on every doc with label-anchored regexes (ADR-013); evidence = the matched source line, verified verbatim in tests.
- Main nodule = first size followed by "nodule" (skips "1.25mm slice thickness"); FEV1/DLCO take the pre-BD table row first.
- Open: form yields `nodule_size "18mm"` and rationale as concatenated sentences (not a summary); malignancy risk limited to Brock/Mayo; names must be ALL CAPS "LAST, FIRST [M.]".

## Task 3 – Consolidation and consistency checks
- `consolidation.py` (`consolidate`, data-driven `PRIORITY` + `MERGERS`) and `consistency.py` (11 check classes, `DEFAULT_CHECKS`, `run_checks`); 38 new tests (90 total).
- Priority is a dict, not if/else; all observations kept with source and evidence (ADR-014).
- Sample case yields exactly the 5 expected flags (4 minor, 1 info), none material.
- Open: UNGROUNDED_VALUE comes in task 6; the additional-lobe check is a proxy (only the main nodule's lobe is extracted); CXR-vs-CT discovery discrepancy intentionally not flagged.

## Task 4 – Criteria and decision engine
- `criteria.py` (4 criterion classes, `DEFAULT_CRITERIA`, public `coagulation_status`) and `decision.py` (`DecisionEngine`); 49 new tests (139 total). Sample case: 4 × PASS → APPROVE.
- Missing data → UNKNOWN, never an exception; FAIL outranks UNKNOWN inside a criterion (ADR-015).
- Lung-RADS must be documented for `SUSPICIOUS_NODULE` (needed for the "missing Lung-RADS" negative scenario) – deviates from the pure-OR wording in ARCHITECTURE §6.
- Engine has no clinical knowledge; empty criteria list → MANUAL_REVIEW.
- Open: ARCHITECTURE §6 wording should be aligned with ADR-015; `docs/CASE_ANALYSIS.md` has uncommitted edits from the review (not mine).

## Task 5 – Explanation, report, pipeline, CLI, golden test
- `explanation.py` (`Explainer`, `TemplateExplainer`), `report.py` (`build_report`, `to_required_json`), `pipeline.py` (`Pipeline`, `build_pipeline`, `run_folder`), `__main__.py`; 17 new tests (156 total).
- Rules-mode output equals the assignment JSON for every key except `reason`; negative scenarios (MRN, INR 2.0, no tissue sampling, no Lung-RADS) → MANUAL_REVIEW (ADR-016).
- `Pipeline.review(extractions)` is the seam for mutating facts; `audit` records mode, explainer, fallbacks, criteria, flags, evidence.
- Open: `--mode llm` raises until task 6; LLM-failure fallback (recorded in `audit.fallbacks`, currently always empty) and `audit.model` come in task 6; `output/output.json` is produced in task 8.

## Task 6 – LLM path
- `llm_client.py` (`LLMClient`, `AnthropicClient`), `extraction/llm.py` (`LLMExtractor`), `extraction/grounding.py` (`ground`), `LLMExplainer`, pipeline fallbacks + grounding, `build_pipeline` modes; template APPROVE reason cut to 2 sentences; `max_tokens` default 4096. 39 new tests (195 total), all with `FakeLLMClient`, no network.
- Fallbacks live in the pipeline and are recorded in `audit.fallbacks` (ADR-017); grounding drops unquoted/unfound values (UNGROUNDED_VALUE) and flags weak evidence (info) for LLM and rules output; the sample case yields no grounding flags.
- LLM explains APPROVE only; MANUAL_REVIEW reasons stay deterministic; no patient identifiers are sent to the explainer.
- Security: `Settings.anthropic_api_key` hidden from `repr`; `tests/conftest.py` blanks the key. A failing test earlier printed the key from the developer's `.env` into the session output – consider rotating that key.
- Open: no live run yet (task 6b); prompt untested against real Claude output; `temperature=0` may be rejected by some newer models.

## Task 6b – Live LLM verification
- Live run `--mode llm` on the sample: `APPROVE`, 4 × PASS, no fallbacks, no `UNGROUNDED_VALUE`/`WEAK_EVIDENCE`, reason 302 chars; saved to `output/output_llm.json`. `scripts/compare_modes.py` + `docs/LLM_VS_RULES.md`: 7 wording-level differences in 69 fields, none on decision-critical values.
- The first live call failed on all documents (forced `tool_choice` rejected; no `temperature` in the SDK) and the pipeline fell back to rules and recorded it – fix in ADR-018 (`tool_choice: auto`, no sampling params). Explainer prompt tightened to ≤ 2 sentences.
- Prompt for extraction unchanged: it needed no fixes. 3 new tests for the compare script's diff logic (198 total); no unit test uses the network.
- Open: LLM output varies between runs (no temperature control) – status cannot; `coagulation_normal` is left null by the LLM for "PT/INR normal".

## Task 7 – Streamlit UI
- `app/streamlit_app.py`: sidebar (mode, API-key status only), sample button or PDF upload, status badge, reason, summary table, criteria ✅/❌/❔, flags grouped by severity, evidence expander, run details, JSON download; 4 new tests via `AppTest` (202 total). Headless start returns HTTP 200.
- No business logic: renders the report/audit only; result kept in session state; uploads go through `ingestion.load_files` via a temp dir (ADR-019).
- Open: the file-uploader widget is not driven by a test (helper tested directly); layout not visually reviewed in a browser by me.

## Task 7b – UI progress feedback
- `Pipeline.run/review(..., on_progress)` emits stage messages (Reading documents, Extracting i/n: file (mode), Fallback to …, Checking consistency, Evaluating criteria, Writing explanation, Done); CLI `--verbose` prints them to stderr; UI runs inside `st.status`, buttons/uploader disabled while running, collapsed summary "STATUS - completed in x s" afterwards. 6 new unit tests + 2 extended UI tests (208 total).
- Callback is optional and failure-proof (ADR-020): core has no UI import and a broken hook cannot change a result.
- Open: no per-document progress bar (only messages); the "Reading documents" message is emitted by `run`, while PDF parsing itself happens just before it in `load_folder`.

## Task 7c – UI polish
- `.streamlit/config.toml` theme; `app/streamlit_app.py` split into small render functions: header + "How it works" (5 steps), large green/amber banner, `st.metric` row, 4 criteria cards, coloured severity badges, tabs (Summary | Evidence | Run details | JSON), sidebar About box, text-only footer. 2 new + 3 updated UI tests (210 total).
- Presentation only: no change to pipeline, results or JSON; no custom HTML/CSS, no logos (ADR-021).
- Open: footer name "Lior Trachtman" taken from the git author (task text had a placeholder) – check it; not reviewed visually in a browser (headless start returns 200).

## Task 8 – README, output, review
- Prompt fix: evidence quotes must be complete clauses (6+ words), may span a line break; live re-run (`--mode llm`): `APPROVE`, no fallbacks, no ungrounded values, tissue-sampling quotes are now full sentences (some rationale quotes are still short fragments).
- Outputs: `output/output.json` + `output_strict.json` (rules, reproducible) and `output_llm.json` (live) – ADR-022. README written for the reviewers (10 sections, ADR table, mermaid diagram, JSON, quality, limitations, repo map).
- Self-review against CLAUDE.md: added missing docstrings on public criteria/check classes and models, typed `Pipeline._explain`; no magic clinical numbers, no `type: ignore`, no prints outside the CLI. 210 tests, ruff clean.
- Open: task 9 (publication prep) still pending; some LLM quotes remain short.

## Task 9 – Publication prep
- Case PDFs and `docs/ASSIGNMENT.md` removed from the repo and history, PDFs git-ignored with a tracked `data/<case>/README.md`; README got "For reviewers – start here" and a problem statement; `CLAUDE.md` and `.claude/commands/task.md` no longer refer to the private notes, which moved to `../interview_notes/` (ADR-023).
- PDF-based tests use `case_dir`/`case_docs` fixtures and skip when the PDFs are absent: 160 pass + 50 skipped without them, 210 pass with them. History rewritten with `git filter-repo` after a full backup in `../interview_notes/backup/`; secret and path scans and a fresh-clone run done (see the task summary).
- Open: no remote created and nothing pushed (commands are printed for the human); `docs/TASKS.md` and `docs/CASE_ANALYSIS.md` still describe the case in detail – decide whether that is acceptable for a public repo; the old API key should be rotated.

## Task 10 – CI, repo polish, final verification
- `.github/workflows/ci.yml` (push + pull_request; Python 3.11 and 3.13 (streamlit>=1.67 needs 3.11+); install, `ruff check`, `ruff format --check`, `pytest -q` – PDF tests skip, no key, no network); CI badge and the repository URL in the README reviewer steps.
- Outside the repo: removed the pre-rewrite `../pa_review.bundle`; final numbers go to `../interview_notes/`.
- Verified after the push: CI green on Python 3.11 and 3.13; repo description and topics set; a clone of the public URL followed the README reviewer steps a–g without changes (CLI `APPROVE`, 210 tests, UI starts, upload path `APPROVE`); live LLM run `APPROVE`, no fallbacks, ~29 s.
- Python floor raised to 3.11 (streamlit>=1.67 needs it): `requires-python`, ruff `target-version`, CI matrix 3.11/3.13, README and CLAUDE.md; ruff's UP042 then required `Severity`, `CheckStatus`, `Status` to be `StrEnum` (values and JSON output unchanged).
