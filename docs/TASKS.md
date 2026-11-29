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
| 7b | UI progress feedback | 10 min |
| 7c | UI polish (presentation only) | 10 min |
| 8 | README, output.json, final review | 15 min |
| 9 | Publication prep (private notes out, history clean, GitHub) | 10 min |
| 10 | Post-publication: CI, repo polish, final verification | 10 min |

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

## Task 7b – UI progress feedback
Problem found in manual testing: after clicking a run button there is no sign that
work is in progress (LLM mode takes several seconds).
- Add an optional progress callback to the pipeline:
  `Pipeline.run(documents, on_progress: Callable[[str], None] | None = None)`.
  It reports stage messages only (no PHI): "Reading documents", "Extracting 2/5:
  <file name> (llm)", "Fallback to rules for <file name>", "Checking consistency",
  "Evaluating criteria", "Writing explanation", "Done". Default `None` = no-op, so the
  CLI and existing tests are unchanged (Observer / callback hook, no UI import in core).
- In the UI wrap the run in `st.status("Reviewing case...", expanded=True)` and write
  each progress message into it; when done, update the label to the final status and
  elapsed seconds, and collapse it. Disable both run buttons while running.
- CLI: `--verbose` prints the same progress messages to stderr.
- Tests: the callback receives the expected stage sequence for the sample case in rules
  mode; a fallback message appears when the fake LLM fails.

---

## Task 7c – UI polish (presentation only, no logic changes)
- `st.set_page_config(page_title="Prior Authorization AI Review", page_icon="🩺", layout="wide")`.
- `.streamlit/config.toml` theme: calm medical palette (primary `#0F6E8C`, light background,
  dark text), consistent font.
- Header: title "Prior Authorization AI Review", subtitle "Robotic-assisted transbronchial
  lung biopsy – AI-assisted pre-approval review", and a one-line principle:
  "LLM extracts and explains · deterministic rules decide · every value is traceable".
- Collapsible "How it works" section: the 5 stages (Ingest → Extract → Check → Decide →
  Explain) as a small horizontal row of numbered steps, 1 sentence each.
- Result area:
  - Large status banner: green for APPROVE, amber for MANUAL_REVIEW, with the reason under it.
  - Key metrics row with `st.metric`: Nodule size, Lung-RADS, SUVmax, FEV1 %, DLCO %, Coagulation.
  - Criteria as 4 cards in a row (icon, name, PASS/FAIL/UNKNOWN, detail).
  - Flags with coloured severity badges (material red, minor amber, info grey).
  - Tabs: "Summary" | "Evidence" | "Run details" | "JSON".
- Sidebar: mode selector, key status, and a short "About" box (what the system does,
  that it is a demo on synthetic data, not clinical advice).
- Footer: "Built by Lior <last name> · Harel AI Engineer home assignment". Text only – do
  not use any company logo or brand assets.
- Keep `AppTest` tests green; update selectors if needed. No change outside `app/` and
  `.streamlit/`.

---

## Task 8 – README, output, review
- First, a small prompt fix found in review of `output/output_llm.json`: some LLM evidence
  quotes are fragments that do not state the value ("tissue diagnosis is",
  "is not accessible via conventional") because the PDF text wraps mid-sentence.
  In the extraction prompt require each quote to be a complete clause (about 6+ words)
  that states the value, allowed to span a line break; make sure grounding normalises
  whitespace/newlines so such quotes still match. Re-run `--mode llm` once to confirm.
- Run the CLI on the sample case → `output/output.json` (with audit) and
  `output/output_strict.json`.
- Write `README.md` for the Harel reviewers (they read it first, it must stand alone).
  Start with a **"For reviewers – start here"** section (numbered, copy-paste ready):
  a. Where to look without running anything: `output/output.json` (rules),
     `output/output_llm.json` (Claude), `docs/DECISIONS.md`, `docs/ARCHITECTURE.md`.
  b. `git clone <repo> && cd pa_review`, create venv, `pip install -r requirements.txt`.
  c. Copy the 5 case PDFs you sent with the assignment into `data/case_PA-2025-847291/`
     (file names do not matter – documents are classified by content). They are not in
     the repo because they are Harel's material.
  d. Run: `python -m pa_review data/case_PA-2025-847291` (rules mode, no key needed);
     optional LLM mode: put `ANTHROPIC_API_KEY` in `.env` and add `--mode llm`.
  e. UI: `streamlit run app/streamlit_app.py` → upload the 5 PDFs → "Review uploaded files".
  f. Tests: `pytest -q` (PDF-based tests are skipped with a clear message if the PDFs
     are missing; all other tests run).
  g. Expected result: `APPROVE` with the JSON from the assignment.
  Then:
  1. What it does (3 lines) and the core principle (LLM extracts/explains, rules decide).
  2. Quick start: install, CLI (rules and llm mode), UI, tests.
  3. Architecture: the mermaid pipeline diagram + one line per stage.
  4. **Design decisions – why**: a table, one row per ADR (decision | why | trade-off),
     linking to `docs/DECISIONS.md` for the full record.
  5. How the recommendation is reached: the 4 criteria, fail-safe rule, severity levels,
     and why this case is APPROVE despite the minor flags.
  6. Output: the required JSON for the case + what `audit` contains; files in `output/`.
  7. Quality: test strategy (unit / integration / negative scenarios / fake LLM / UI),
     test count, LLM vs rules comparison result.
  8. How it was built: spec-first, AI-assisted development with Claude Code
     (CLAUDE.md, TASKS.md, PROGRESS.md, ADRs, review of every task).
  9. Known limitations and future work (from INTERVIEW_PREP "limitations" + latency,
     parallel extraction, eval set, per-CPT policy rules, OCR, PHI deployment).
  10. Repository map (one line per folder/doc).
- Self-review against CLAUDE.md coding rules; fix issues; final `pytest -q` and `ruff check .`.

---

## Task 9 – Publication prep (before pushing to GitHub)
Goal: the repository contains only what the reviewers should see. The repo will be
PUBLIC, so it must not contain Harel's material.
-1. Commit the pending `docs/TASKS.md` / `docs/INTERVIEW_PREP.md` edits first
   (`docs: review notes`) so the tree is clean.
-0.5. README was written before the reviewer section was specified: add the
   **"For reviewers – start here"** section (items a–g in Task 8) at the top of README,
   remove `docs/ASSIGNMENT.md` from the repository map, and add a short "Problem
   statement" paragraph (task, documents, APPROVE/MANUAL_REVIEW logic, expected result).
   Mark ADR-004 as "Superseded in part by ADR-018 (tool offered with tool_choice auto)".
0. Remove Harel's material from the repo: `data/case_PA-2025-847291/*.pdf` and
   `docs/ASSIGNMENT.md` (keep a short problem statement in README instead, and make
   CLAUDE.md point to README). Add `data/**/*.pdf` to `.gitignore` and a tracked
   `data/case_PA-2025-847291/README.md` explaining where to put the 5 PDFs. The local
   PDF files stay on disk (untracked) so everything still runs here.
   Tests that need the PDFs must `pytest.skip("Sample PDFs not found – copy them into
   data/case_PA-2025-847291/")` via a shared fixture in `tests/conftest.py`; all other
   tests must still run. Verify both ways (with and without the PDFs).
1. Move `docs/INTERVIEW_PREP.md` OUT of the repository to `../interview_notes/INTERVIEW_PREP.md`
   (personal notes). Update `.claude/commands/task.md` and CLAUDE.md so nothing refers to it.
2. These files are in git history. Remove them from all history with
   `git filter-repo --path docs/INTERVIEW_PREP.md --path docs/ASSIGNMENT.md --path-glob 'data/*/*.pdf' --invert-paths` (install with
   `.venv/bin/pip install git-filter-repo`; requires a clean working tree). Verify with
   `git log --all -- docs/INTERVIEW_PREP.md docs/ASSIGNMENT.md 'data/*.pdf'` (must be empty).
   Back up the PDFs and the notes before running filter-repo.
3. Secret scan of the whole history: `git log -p --all | grep -nE "sk-ant|ANTHROPIC_API_KEY=.+"`
   must find nothing; confirm `.env`, `.venv/`, caches and `.DS_Store` are not tracked.
4. Confirm no absolute local paths or usernames in tracked files
   (`git grep -n "/Users/"`).
5. Make sure a fresh clone works exactly as the README's reviewer steps say: clone to a
   temp dir, venv, install, `pytest -q` (PDF tests skipped), then copy the PDFs in and run
   `pytest -q` and the CLI in rules mode.
6. Do NOT create the remote or push – print the exact commands for the human:
   `gh repo create <name> --public --source . --push` (or the git remote + push variant).

---

## Task 10 – Post-publication: CI, repo polish, final verification
The repo is public at https://github.com/Liortra/prior-auth-ai-review (remote `origin`, branch `main`).
1. **Cleanup outside the repo:** delete `../pa_review.bundle` (a pre-rewrite copy of the
   history created during publishing). Do not touch `../interview_notes/`.
2. **CI:** add `.github/workflows/ci.yml` – on push and pull_request; matrix Python 3.10
   and 3.12; `pip install -r requirements.txt`; `ruff check .`; `ruff format --check .`;
   `pytest -q` (PDF-based tests skip because the PDFs are not in the repo; no API key,
   no network). Add a CI status badge at the top of README.
3. **README:** add the repository URL in the reviewer section clone command.
4. Commit (`ci: GitHub Actions for lint and tests (task 10)`) and `git push`.
   Verify the workflow run is green: `gh run list --limit 1` / `gh run watch`.
   If it fails, fix and push again until green.
5. **Repo metadata:** `gh repo edit --description "AI-assisted prior authorization review:
   LLM extracts and explains, deterministic rules decide" --add-topic python,llm,claude,
   healthcare,prior-authorization,pydantic,streamlit`.
6. **Final reviewer simulation:** clone the public URL into a temp dir and follow the
   README reviewer steps a–g exactly (copy the PDFs from the local `data/` folder into the
   clone). Report any step that does not work as written and fix the README if needed.
7. **New API key check** (only if `.env` has a key; never read or print it): run
   `python -m pa_review data/case_PA-2025-847291 --mode llm --verbose` once and confirm
   APPROVE with no fallbacks. Do not commit the output unless it is meant to replace
   `output/output_llm.json`.
8. Append a "Final numbers" section to `../interview_notes/INTERVIEW_PREP.md` (outside the
   repo): repo URL, CI, test count (total / skipped without PDFs), LLM run latency,
   LLM vs rules agreement (62/69, 0 decision-critical differences), number of ADRs.
9. Finish with a checklist for the human: key rotated? email sent? CI green? link opens
   in a private browser window?
