# Implementation tasks for Claude Code

Run them in order. The only manual step is opening Claude Code in the project
folder (`cd ~/Desktop/ai/pa_review && claude`). Everything else, including
environment setup, is a task: start each one with `/task <N>` (see
`.claude/commands/task.md`). Claude Code runs the tests and commits at the end
of each task; the human reviews with `git show` and reads `docs/PROGRESS.md`.

Time budget ≈ 2 h total.

| # | Task | Est. |
|---|---|---|
| 0 | Environment setup (git, venv, deps, sanity checks) | 5 min |
| 1 | Config + ingestion | 10 min |
| 2 | Rules extractor | 20 min |
| 3 | Consolidation + consistency checks | 20 min |
| 4 | Criteria + decision engine | 15 min |
| 5 | Explanation + report + pipeline + CLI + golden test | 20 min |
| 6 | LLM client + LLM extractor + grounding + LLM explainer | 20 min |
| 6b | Live LLM verification (when the API key exists) | 10 min |
| 7 | Streamlit UI | 10 min |
| 8 | README, output.json, final review | 10 min |

---

## Task 0 – Environment setup
**Do**
1. Check `python3 --version` is ≥ 3.10. If not, stop and report (do not install Python).
2. `git init` (skip if `.git` exists). Confirm `.gitignore` covers `.venv/`, `.env`, caches.
3. Delete the leftover `setup/` folder (its `task.md` is already in `.claude/commands/`).
4. `python3 -m venv .venv` and `.venv/bin/pip install -r requirements.txt`.
5. `cp .env.example .env` if `.env` does not exist (leave the key empty).
6. Sanity checks: `.venv/bin/python -c "import pa_review.models"`, `.venv/bin/ruff check .`,
   `.venv/bin/python -m pytest -q` (exit code 5 = "no tests collected" is expected here).
7. Initial commit: `chore: project setup (docs, domain contract, tooling)`.

**Done when** all sanity checks pass and `git log` shows the initial commit.
No ADR needed; PROGRESS entry: one line with the Python version and package versions of pydantic/anthropic/pdfplumber.

---

## Task 1 – Config and ingestion
**Build**
- `pa_review/config.py`: `Settings` (frozen dataclass) loaded from env/.env:
  `anthropic_api_key`, `model` (default `claude-sonnet-5-5`, env `PA_MODEL`),
  `max_tokens`, `llm_timeout_s`. `Thresholds` (frozen dataclass) with every value
  listed in ADR-008 plus `NODULE_SIZE_TOLERANCE_MM=2`, `PFT_TOLERANCE_POINTS=2`,
  `SUSPICIOUS_LUNG_RADS={"4A","4B","4X"}`, `BIOPSY_CPT={"31628","31629"}`,
  `NODULE_ICD={"R91.1","R91.8"}`, `NAVIGATION_CPT="31627"`, `ADDITIONAL_LOBE_CPT="31632"`.
- `pa_review/ingestion.py`: `load_folder(path) -> list[Document]`,
  `load_files(paths) -> list[Document]`, `classify(text) -> DocType` (keyword
  rules, first match wins), skip `~$*` temp files, raise `IngestionError` when no PDFs.
  Use `pdfplumber`.
- `pa_review/errors.py`: `PAReviewError` base, `IngestionError`, `ExtractionError`, `LLMError`.

**Tests** `tests/unit/test_ingestion.py`: the 5 sample PDFs classify as in
`docs/CASE_ANALYSIS.md`; empty folder raises; classify() on short strings.

**Done when** tests green, ruff clean.

---

## Task 2 – Rules extractor
**Build**
- `pa_review/extraction/base.py`: `class Extractor(Protocol): name: str; def extract(self, doc: Document) -> DocExtraction`.
- `pa_review/normalize.py`: `to_iso_date` (MM/DD/YYYY, "Month D, YYYY"),
  `format_name("JOHNSON, MARGARET A.") -> "Margaret A. Johnson"`, `lobe_of(text)`
  (handles "right upper lobe" and RUL/LLL abbreviations), `age_on(dob, date)`.
- `pa_review/extraction/rules.py`: `RulesExtractor` filling every
  `DocExtraction` field it can, with `evidence[field]` = the matched line.
  One small private function per field group; patterns compiled at module level.
  Tip: the main nodule is the FIRST nodule size mentioned (the CT also lists a
  4 mm benign nodule). FEV1 = first "% pred" value (pre-bronchodilator).

**Tests** `tests/unit/test_rules_extractor.py`: run on each sample PDF and assert
the per-document values from `docs/CASE_ANALYSIS.md` (parametrised).
`tests/unit/test_normalize.py`.

---

## Task 3 – Consolidation and consistency checks
**Build**
- `pa_review/consolidation.py`: `consolidate(extractions) -> CaseFacts` using the
  source-priority table in ARCHITECTURE §4, keeping all observations.
  The priority table is data (a dict), not if/else chains.
- `pa_review/consistency.py`: `class ConsistencyCheck(Protocol): code; def run(facts, thresholds) -> list[Flag]`,
  one class per row of ARCHITECTURE §5 (except UNGROUNDED_VALUE, produced in task 6),
  `DEFAULT_CHECKS` list, `run_checks(facts, checks=DEFAULT_CHECKS) -> list[Flag]`.

**Tests** priority selection; each check has a passing and a triggering test
built from hand-made `CaseFacts`; on the sample case exactly the flags listed in
CASE_ANALYSIS are produced, none material.

---

## Task 4 – Criteria and decision engine
**Build**
- `pa_review/criteria.py`: `class Criterion(Protocol): id; description; def evaluate(facts, thresholds) -> CheckResult`,
  the 4 criteria of ARCHITECTURE §6, `DEFAULT_CRITERIA`. Each result carries
  human-readable `detail` and `evidence` (quotes from observations).
  Missing data → `UNKNOWN`, never an exception.
- `pa_review/decision.py`: `DecisionEngine(criteria).decide(facts, flags, thresholds) -> tuple[Decision, list[CheckResult]]`
  implementing ARCHITECTURE §7 only.

**Tests** each criterion PASS / FAIL / UNKNOWN; engine: all pass → APPROVE;
one UNKNOWN → MANUAL_REVIEW; material flag → MANUAL_REVIEW; minor flag → still APPROVE.

---

## Task 5 – Explanation, report, pipeline, CLI, golden test
**Build**
- `pa_review/explanation.py`: `Explainer` Protocol; `TemplateExplainer` building
  the reason from facts (APPROVE: finding + recommendation + why this approach +
  coagulation; MANUAL_REVIEW: list blocking reasons).
- `pa_review/report.py`: `build_report(...) -> CaseReport`, `to_required_json(report, include_audit=True) -> dict`
  per ARCHITECTURE §8 (exact key order, ints for whole percentages).
- `pa_review/pipeline.py`: `Pipeline(extractor, explainer, criteria, checks, thresholds).run(documents) -> CaseReport`,
  `build_pipeline(settings) -> Pipeline` (factory), `run_folder(path) -> dict`.
- `pa_review/__main__.py`: `python -m pa_review <folder> [--out FILE] [--strict-schema] [--mode auto|rules|llm]`.

**Tests** `tests/integration/test_sample_case.py`: rules mode output equals the
required JSON from `docs/ASSIGNMENT.md` for every key except `recommendation.reason`
(assert non-empty, mentions "right upper lobe"). Negative scenarios from CLAUDE.md
by mutating extractions before consolidation → MANUAL_REVIEW with the right reason.

---

## Task 6 – LLM path
**Build**
- `pa_review/llm_client.py`: `LLMClient` Protocol `call_tool(system, user, tool_name, schema) -> dict`
  and `complete(system, user) -> str`; `AnthropicClient` adapter (temperature 0,
  timeout, 2 retries, raises `LLMError`). Raise the `max_tokens` default to 4096 in
  `config.py` and `.env.example` (a full extraction with evidence quotes can exceed 2048).
- `pa_review/extraction/llm.py`: `LLMExtractor(client)`; prompt in a module
  constant; schema = `DocExtraction.model_json_schema()`; validate with Pydantic;
  set `source`/`doc_type` from the Document (do not trust the LLM for these).
- `pa_review/extraction/grounding.py`: `ground(extraction, doc) -> (DocExtraction, list[Flag])`.
  Two levels: (1) the quote must exist in the source text, else drop the value and
  raise `UNGROUNDED_VALUE` (minor); (2) for scalar values (numbers, short codes such as
  Lung-RADS, MRN, dates in the source format) check that the value appears in its quote,
  else raise `WEAK_EVIDENCE` (info) without dropping. Apply level 2 to the rules
  extractor output too (some rules quotes are the first matching line only).
- `LLMExplainer(client)` in explanation.py: given facts, decision and checks,
  write 1–3 sentences; must not contradict the status; on any error fall back to
  `TemplateExplainer`.
- Tighten `TemplateExplainer` APPROVE reason to at most 2 sentences in the style of
  the assignment's expected reason: finding (lobe, size, Lung-RADS) + recommendation,
  then why the approach fits (lesion location + COPD / pneumothorax risk). No verbatim
  rationale paste and no flag codes – flags are already in `audit`. Keep MANUAL_REVIEW
  reasons listing the blocking rules.
- Pipeline: LLM extraction failure for a document → RulesExtractor for that
  document; record in `audit.fallbacks`.

**Tests** with `FakeLLMClient` (returns canned dicts): valid output parsed;
invalid output → fallback; hallucinated value with fake quote is dropped and flagged;
explainer error → template reason. No network.

---

## Task 6b – Live LLM verification (needs `ANTHROPIC_API_KEY` in `.env`)
- Run `python -m pa_review data/case_PA-2025-847291 --mode llm --out output/output_llm.json`.
- Write `scripts/compare_modes.py`: run rules and LLM extraction, print a per-field
  table of disagreements (field, rules value, LLM value, source). Save the result to
  `docs/LLM_VS_RULES.md`.
- If the LLM misses or mis-reads fields, improve the prompt / field descriptions
  (not the decision logic). Record notable prompt changes in PROGRESS.
- Confirm `status == APPROVE`, no `UNGROUNDED_VALUE` flags, and a short reason.
- No unit tests may call the network; this task is a manual verification run.

---

## Task 7 – Streamlit UI
`app/streamlit_app.py`: sidebar (mode selector, API-key status), main area:
"Use sample case" button or PDF upload → run pipeline → status badge, reason,
clinical summary table, criteria table (✅/❌/❔), flags grouped by severity,
evidence expander, JSON download button. No business logic in the UI.

---

## Task 8 – README, output, review
- Run the CLI on the sample case → `output/output.json` (with audit) and
  `output/output_strict.json`.
- Write `README.md`: what it does, quick start, how the decision is made
  (short, link to ARCHITECTURE/DECISIONS), sample output, known limitations,
  future work (see INTERVIEW_PREP "limitations" list).
- Self-review against CLAUDE.md coding rules; fix issues; final `pytest -q` and `ruff check .`.
