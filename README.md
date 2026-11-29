# Prior Authorization AI Review

[![CI](https://github.com/Liortra/prior-auth-ai-review/actions/workflows/ci.yml/badge.svg)](https://github.com/Liortra/prior-auth-ai-review/actions/workflows/ci.yml)

Reads the medical documents of one prior-authorization request (robotic-assisted
transbronchial lung biopsy), extracts the relevant facts, checks them, and returns
`APPROVE` or `MANUAL_REVIEW` with a reason, in the JSON schema of the assignment.

**Core principle: the LLM extracts and explains; deterministic code decides.** No LLM
output can set or change `recommendation.status`. Missing or uncertain data goes to
`MANUAL_REVIEW`; the system never auto-approves on a guess, and there is no DENY path
(out of scope per the assignment).

## For reviewers - start here

1. **Without running anything:** [`output/output.json`](output/output.json) (rules mode),
   [`output/output_llm.json`](output/output_llm.json) (Claude), [`docs/DECISIONS.md`](docs/DECISIONS.md),
   [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
2. **Install:**
   ```bash
   git clone https://github.com/Liortra/prior-auth-ai-review.git && cd prior-auth-ai-review
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. **Add the case documents:** copy the 5 PDFs you sent with the assignment into `data/case_PA-2025-847291/`
   (documents are classified by content, so the app does not depend on file names; the tests expect the original
   names `01_...` to `05_...`). They are not in this repository because they are your material.
4. **Run (rules mode, no API key needed):** `python -m pa_review data/case_PA-2025-847291`.
   Optional LLM mode: put `ANTHROPIC_API_KEY` in `.env` (see `.env.example`) and add `--mode llm`.
5. **UI:** `streamlit run app/streamlit_app.py`, upload the 5 PDFs, click "Review uploaded files".
6. **Tests:** `pytest -q`. Tests that need the PDFs are skipped with a clear message if the PDFs are missing
   (160 run, 50 skipped); with the PDFs all 210 run. No test uses the network or an API key.
7. **Expected result:** `APPROVE` with the JSON shown in section 5.

## Problem statement

Given the documents of one prior-authorization request - the request form, clinical notes (H&P), CT chest report,
laboratory results and pulmonary function tests - decide whether a robotic-assisted transbronchial lung biopsy can be
approved. Extract the request details (patient, physician, procedure, CPT/ICD codes, date, facility) and the medical
facts (nodule location, size and characteristics, Lung-RADS, PET result, malignancy risk, FEV1/DLCO, coagulation, reason
for the approach), summarise them, check the request with simple logic, and return a recommendation with a reason.

`APPROVE` when there is a suspicious nodule needing work-up, a medical recommendation for tissue sampling, a procedure
that matches the findings and the patient's condition, and no clear contraindication in the pre-procedure tests.
`MANUAL_REVIEW` when information is insufficient, documents contradict each other materially, or the findings cannot be
clearly linked to the procedure. A complex rejection scenario is out of scope. For the supplied case the expected result
is `APPROVE` (JSON in section 5).

## 1. Quick start

Python 3.11+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # optional: set ANTHROPIC_API_KEY to enable LLM mode

# CLI - offline, deterministic (rules extractor + template explanation)
python -m pa_review data/case_PA-2025-847291 --mode rules --out output/output.json
# CLI - LLM mode (needs ANTHROPIC_API_KEY); --verbose prints progress to stderr
python -m pa_review data/case_PA-2025-847291 --mode llm --verbose --out output/output_llm.json
# --mode auto (default) uses the LLM only when a key is configured; --strict-schema omits `audit`

streamlit run app/streamlit_app.py     # demo UI (sample case button or PDF upload)
pytest -q                              # 210 tests with the PDFs (PDF-based ones skip without them); no network
ruff check . && ruff format --check .  # lint
```

Without an API key everything works in rules mode. If an LLM call fails, the affected
document (or the explanation) falls back to rules/template and the fallback is recorded
in `audit.fallbacks`.

## 2. Architecture

```mermaid
flowchart LR
    A[PDF files] --> B[Ingestion<br/>text + doc_type]
    B --> C{Extractor<br/>Strategy}
    C -->|API key| C1[LLMExtractor<br/>Claude tool use]
    C -->|no key / LLM error| C2[RulesExtractor<br/>regex]
    C1 --> G[Grounding check<br/>quotes exist in source?]
    C2 --> G
    G --> D[Consolidation<br/>CaseFacts]
    D --> E[Consistency checks<br/>Flags]
    D --> F[Approval criteria<br/>CheckResults]
    E --> H[Decision engine<br/>deterministic]
    F --> H
    H --> I{Explainer<br/>Strategy}
    I --> I1[LLMExplainer]
    I --> I2[TemplateExplainer]
    I1 --> J[Report builder<br/>required JSON + audit]
    I2 --> J
```

| Stage | Module | What it does |
|---|---|---|
| Ingestion | `ingestion.py` | PDFs to text, classifies each document by its header (form, notes, CT, labs, PFT). |
| Extraction | `extraction/` | One `DocExtraction` per document: Claude via forced structured output, or regex rules. |
| Grounding | `extraction/grounding.py` | Every value needs a verbatim quote that exists in the source; otherwise it is dropped and flagged. |
| Consolidation | `consolidation.py` | Picks one value per field by source priority (CT for imaging, PFT for lung function, ...), keeps all observations. |
| Consistency | `consistency.py` | Cross-document checks (identity, size, location, Lung-RADS, PFT, SUV, coding, age) produce flags. |
| Criteria | `criteria.py` | The four approval criteria, each PASS / FAIL / UNKNOWN with detail and evidence. |
| Decision | `decision.py` | `APPROVE` only if every criterion passes and no material flag exists. Contains no clinical knowledge. |
| Explanation | `explanation.py` | Words the decision (template or LLM); can never change it. |
| Report | `report.py` | Builds the required JSON plus an `audit` object. |
| Orchestration | `pipeline.py`, `__main__.py` | Wiring/factory, fallbacks, progress callback, CLI. |

Patterns: Pipeline, Strategy behind Protocols (`Extractor`, `Explainer`, `LLMClient`), Factory
(`build_pipeline`), Dependency Injection (tests use fakes), Adapter over the Anthropic SDK,
rule objects registered in lists for criteria and checks (Open/Closed), Observer-style progress
callback. Full detail: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## 3. Design decisions - why

Full records (context, alternatives, consequences) are in [`docs/DECISIONS.md`](docs/DECISIONS.md).

| ADR | Decision | Why | Trade-off |
|---|---|---|---|
| 001 | LLM extracts and explains; rules decide | Reproducible, testable, auditable; no hallucinated approvals | Rules must be written and maintained |
| 002 | Extract per document, then consolidate | Provenance and detection of cross-document contradictions | One LLM call per document |
| 003 | Evidence quote per value, verified in code | Cheap deterministic hallucination guard | Terse quotes can look weak (flagged, not dropped) |
| 004 | Pydantic model is the tool schema | One source of truth; invalid output fails loudly | Schema changes ripple to the prompt (see 018 for the tool-call mode) |
| 005 | Regex extractor as offline fallback and baseline | Works without a key; resilient to LLM outages | Tuned to this layout, does not generalise |
| 006 | Unknown means manual review | Wrong approvals/denials cost more than a human look | More cases go to a reviewer |
| 007 | Material vs minor/info flags | Medical necessity and billing accuracy are different questions | The line between the two is a policy call |
| 008 | Thresholds in `config.py` | Policy a clinician must be able to review | Values are illustrative, not clinical guidance |
| 009 | No PHI in logs; LLM behind an adapter | Production can use a compliant deployment (e.g. in-region Bedrock) | Adapter must be implemented per provider |
| 010 | Streamlit demo UI | Fastest clean demo | Not a production front end |
| 011 | Exact required schema plus an `audit` key | Contract kept; full traceability | Extra key (omit with `--strict-schema`) |
| 012 | Classify documents by header keywords | Deterministic and offline | Unusual titles become `unknown` |
| 013 | Label-anchored regexes on every document | Less code than per-type extractors | New layouts need new patterns |
| 014 | Priority table and check registry as data | Policy changes without touching control flow | Messages never contain values; one check is a proxy |
| 015 | Lung-RADS must be documented; numbers beat prose | Matches the "missing Lung-RADS" scenario; safer | More conservative than a pure OR rule |
| 016 | `review(extractions)` seam; explainer gets results and flags | Fast negative tests; LLM explainer fits the same interface | Two entry points to keep consistent |
| 017 | Pipeline owns fallbacks; grounding drops unquoted values | Honest audit trail; fail-safe on LLM faults | Over-strict if a model omits quotes |
| 018 | Tool offered with `tool_choice: auto`, no sampling params | Found in the live run: current models reject forced tools | Weaker guarantee, covered by fallback |
| 019 | UI renders the report only | UI cannot disagree with the JSON | Less interactivity |
| 020 | Progress via optional callback | Core has no UI dependency; CLI and UI share it | A failing callback is ignored silently |
| 021 | Built-in Streamlit styling | No custom HTML, robust and testable | Less pixel control |

## 4. How the recommendation is reached

Four criteria, each `PASS`, `FAIL` or `UNKNOWN` (thresholds in `pa_review/config.py`):

1. **Suspicious nodule**: a nodule and its Lung-RADS category are documented, and the category is 4A/4B/4X or the malignancy risk is at least 65%.
2. **Tissue sampling recommended**: at least one clinical document recommends biopsy/tissue diagnosis.
3. **Procedure matches findings**: a bronchoscopic biopsy, a biopsy CPT (31628/31629), a nodule ICD-10 (R91.1/R91.8) and a documented rationale for the approach.
4. **No contraindication**: INR <= 1.5, platelets >= 50k, PTT <= 40 s, FEV1 >= 40%. Numeric lab values decide; an explicit "coagulation normal" only fills a missing number.

**Fail-safe rule:** a criterion with missing data is `UNKNOWN`, which blocks approval exactly like `FAIL`. A definite defect outranks a gap inside a criterion.

**Flags** from cross-document checks have three severities. *Material* (patient identity, nodule size or location, Lung-RADS, PFT or SUV mismatch) blocks approval. *Minor* (coding, age, missing secondary report) and *info* are reported to the reviewer and never change the status.

`APPROVE` = all four criteria pass and no material flag. Everything else is `MANUAL_REVIEW`, with the blocking reasons listed.

**Why this case is APPROVE despite the minor flags.** The sample documents contain real discrepancies: CPT 31632 ("each additional lobe") with a single-lobe target, no +31627 navigation code, no PET report attached although SUVmax is cited, and age 72 on documents where the date of birth gives 73. They are coding or clerical issues: identity (name, DOB, MRN) matches across documents, and nodule size, location, Lung-RADS, FEV1, DLCO and SUVmax agree. So medical necessity is unaffected, and the flags are surfaced in `audit` for the human reviewer.

## 5. Output

Required JSON for the sample case (`output/output_strict.json`, rules mode):

```json
{
  "case_id": "PA-2025-847291",
  "patient": {"name": "Margaret A. Johnson", "date_of_birth": "1952-03-15", "mrn": "847291"},
  "request": {
    "procedure": "Robotic-Assisted Transbronchial Lung Biopsy",
    "cpt_codes": ["31629", "31632", "77012"],
    "requested_date": "2025-12-10"
  },
  "clinical_summary": {
    "finding": "Suspicious right upper lobe pulmonary nodule",
    "nodule_size": "18 x 15 mm",
    "lung_rads": "4B",
    "suv_max": 4.2,
    "fev1_percent": 62,
    "dlco_percent": 58,
    "coagulation_status": "Normal"
  },
  "recommendation": {
    "status": "APPROVE",
    "reason": "The clinical findings (suspicious right upper lobe nodule, 18 x 15 mm, Lung-RADS 4B) support tissue diagnosis. The requested Robotic-Assisted Transbronchial Lung Biopsy is appropriate based on the lesion location and the patient's pulmonary condition (FEV1 62%, lower pneumothorax risk than CT-guided biopsy)."
  }
}
```

The extra top-level `audit` object holds: extraction mode, explainer and model, `fallbacks`, the processed
documents, the result of every criterion (status, detail, evidence), all flags with severity and sources,
`blocking_reasons`, and per-field evidence (`field -> [{source, value, quote}]`).

| File | Content |
|---|---|
| `output/output.json` | Sample case, rules mode, with `audit` (deterministic, reproducible without a key) |
| `output/output_strict.json` | Same, exact required schema only (`--strict-schema`) |
| `output/output_llm.json` | Sample case in LLM mode (Claude extraction and explanation), with `audit` |

## 6. Quality

- **Tests: 210** (190 unit, 20 integration; 50 need the case PDFs and skip without them), no network and no API key. Unit tests build `CaseFacts` / `DocExtraction` by hand;
  each criterion and consistency check has passing and failing/unknown cases.
- **Golden test:** the sample case yields exactly the expected values of [`docs/CASE_ANALYSIS.md`](docs/CASE_ANALYSIS.md)
  and the required JSON (all keys except the free-text reason), `APPROVE`, and exactly the five expected non-blocking flags.
- **Negative scenarios** (facts mutated before consolidation): MRN mismatch, INR 2.0, no tissue-sampling recommendation,
  missing Lung-RADS - all `MANUAL_REVIEW` with the right reason.
- **LLM path with a `FakeLLMClient`:** valid output, invalid output falls back to rules, hallucinated value with a fake
  quote is dropped and flagged, explainer failure falls back to the template, contradicting explanation is rejected.
- **UI:** Streamlit `AppTest` smoke tests (sample case, error path, banners, metrics, badges).
- **Live verification:** the LLM mode was run against the real API (`output/output_llm.json`): `APPROVE`, no fallbacks, no
  ungrounded values. Rules vs LLM extraction ([`docs/LLM_VS_RULES.md`](docs/LLM_VS_RULES.md)): 62 of 69 fields identical; the
  7 differences are wording or granularity, none on a decision-critical value. The live run also exposed that current models
  reject a forced tool call, which the fake client could not show (ADR-018).

## 7. How it was built

Spec-first, AI-assisted development with Claude Code. Before any code: the project rules for the agent
([`CLAUDE.md`](CLAUDE.md)), the architecture, the ADRs, a manual analysis of the sample case used as ground truth, and
the domain contract (`pa_review/models.py`). Work was split into small tasks ([`docs/TASKS.md`](docs/TASKS.md)), each
run with the same workflow (`/task N`): read the docs, state the scope, implement, test, lint, record an ADR when a
decision was not covered, log it in [`docs/PROGRESS.md`](docs/PROGRESS.md), commit once. Every task was reviewed before
the next one started, and tests assert against the hand-made ground truth, so the agent cannot pass by matching its
own output.

## 8. Known limitations and future work

- The regex extractor is tuned to this layout (fallback and baseline only); a new layout needs the LLM or new patterns.
- Thresholds are illustrative defaults and need clinical validation; criteria are for one procedure and should be loaded per CPT from policy.
- `CPT_ADDITIONAL_LOBE_UNSUPPORTED` is a proxy (only the main nodule is extracted); coding checks are basic (no NCCI edit tables).
- Text PDFs only: scans need OCR (Textract/Tesseract) or a vision model. No PET report parsing (none supplied).
- No DENY path and no reviewer feedback loop. Evidence quotes from the LLM can still be fragments, although the prompt asks for complete clauses.
- Latency: extraction calls are sequential; they are independent and could run in parallel, with prompt caching.
- Only one evaluation case; a labelled set of varied documents would allow measuring extraction accuracy and drift.
- LLM text varies between runs (current models take no sampling parameters); the status cannot, because rules decide.
- PHI: production needs a compliant deployment (BAA / in-region, e.g. Bedrock), access control and audit logging. This is a demo on synthetic data, not clinical advice.

## 9. Repository map

| Path | Content |
|---|---|
| `pa_review/` | The package: stages as listed in section 2, `models.py` (domain contract), `config.py` (settings, thresholds), `errors.py` |
| `app/streamlit_app.py` | Demo UI; calls the pipeline and renders the report |
| `.streamlit/config.toml` | UI theme |
| `scripts/compare_modes.py` | Manual tool: rules vs LLM extraction, per-field disagreements |
| `tests/unit/`, `tests/integration/` | Unit tests per module; golden, negative-scenario and UI tests; `fakes.py` has the fake LLM client |
| `data/case_PA-2025-847291/` | Place for the five case PDFs (not included; see its README) |
| `output/` | Results for the sample case (see section 5) |
| `docs/ARCHITECTURE.md` | Pipeline, patterns, rules |
| `docs/DECISIONS.md` | ADRs |
| `docs/CASE_ANALYSIS.md` | Manual analysis of the sample case (ground truth for tests) |
| `docs/LLM_VS_RULES.md` | Result of the live comparison |
| `docs/TASKS.md`, `docs/PROGRESS.md` | The build plan and the log of what was done |
| `CLAUDE.md` | Project rules for the AI coding agent |
