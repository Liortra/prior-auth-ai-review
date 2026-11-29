# Architecture Decision Records

Short records of *why* the system is built this way. Format: context →
decision → alternatives → consequences.

---

## ADR-001 – The LLM extracts and explains; deterministic rules decide
**Context.** A prior-authorization decision affects patient care and money. An
insurer must be able to explain, audit and reproduce every decision.
**Decision.** The LLM only turns unstructured text into structured fields and
writes the human-readable reason. The `APPROVE`/`MANUAL_REVIEW` status comes
from plain Python rules over those fields.
**Alternatives.** (a) One prompt "read these documents and decide" – fastest to
build, but non-deterministic, hard to test, can hallucinate an approval, and
offers no audit trail. (b) Pure rules/regex – deterministic but brittle on new
document layouts.
**Consequences.** Decisions are reproducible and unit-testable; each criterion
can be shown to a reviewer or regulator. The LLM's weakness (hallucination)
is confined to extraction, where it is checked (ADR-003).

## ADR-002 – Extract per document, then consolidate
**Context.** The same fact (nodule size, FEV1) appears in several documents.
The assignment asks to detect material inconsistencies between documents.
**Decision.** Extract each document into its own `DocExtraction`, keep every
observation with its source, then consolidate by source priority (the CT
report is authoritative for imaging, the PFT report for lung function, etc.).
**Alternatives.** One extraction over all documents concatenated – cheaper,
but loses provenance and hides contradictions.
**Consequences.** Cross-document checks become trivial comparisons; every output
value can be traced to a document and quote. Cost: one LLM call per document.

## ADR-003 – Evidence quotes + grounding verification
**Context.** LLMs can produce plausible values that are not in the source.
**Decision.** Every extracted field must carry a verbatim quote. Code verifies
the quote exists in the document text; ungrounded values are dropped and
flagged.
**Consequences.** Cheap, deterministic hallucination guard. A dropped critical
value results in `UNKNOWN` → `MANUAL_REVIEW` (ADR-006), never a silent approval.

## ADR-004 – Structured output via forced tool use + Pydantic (superseded in part by ADR-018: tool offered with `tool_choice: auto`)
**Decision.** The `DocExtraction` Pydantic model generates the JSON schema for a
forced tool call; the response is validated by the same model.
**Why.** One source of truth for the schema; field descriptions double as
prompt instructions; invalid output fails loudly instead of corrupting data.

## ADR-005 – Rules extractor as offline fallback and baseline
**Context.** No API key during development; reviewers may run without a key;
LLM APIs can fail.
**Decision.** A regex `RulesExtractor` implements the same `Extractor` protocol.
It is selected automatically when no key exists or the LLM call fails.
**Trade-off.** Regexes are tuned to this document layout and would not
generalise; in production they would serve as a cross-check, not the primary path.

## ADR-006 – Fail-safe: unknown means manual review
**Decision.** A criterion with missing data returns `UNKNOWN`, which blocks
auto-approval exactly like `FAIL`. There is no automatic denial.
**Why.** The cost of a wrong approval (or of a wrong denial) is much higher than
the cost of a human looking at the case. Automation should remove easy work,
not take risky decisions.

## ADR-007 – Two severity levels for inconsistencies
**Context.** The sample case contains real discrepancies (CPT 31632 billed for
an "additional lobe" with a single-lobe target; age 72 vs 73; PET report
referenced but not attached), yet the expected answer is `APPROVE`.
**Decision.** `MATERIAL` flags (identity, nodule size/location, Lung-RADS, PFT,
SUV mismatch) block approval. `MINOR` flags (coding, age, missing secondary
report) and `INFO` flags are surfaced to the reviewer without changing status.
**Why.** Medical necessity and billing accuracy are different questions. The
assignment asks whether the procedure is justified; coding issues are routed to
the reviewer as notes. This matches how utilisation-management teams split
clinical review from coding review.

## ADR-008 – Clinical thresholds in one config module
**Decision.** Lung-RADS suspicious categories, malignancy-risk threshold (65%,
ACCP "high pre-test probability"), INR ≤ 1.5, platelets ≥ 50k, PTT ≤ 40 s,
FEV1 ≥ 40% live in `config.py`.
**Why.** Thresholds are policy, not code. They must be reviewed by a clinician
and changed without touching logic. Values are reasonable defaults for the
exercise, **not clinical guidance**.

## ADR-009 – PHI handling
**Decision.** No document text or patient identifiers in logs. The LLM client is
an adapter so production can point to a compliant deployment (e.g. Claude on
AWS Bedrock in-region, with a BAA / Israeli privacy-law compliance) without
code changes.

## ADR-010 – Streamlit for the demo UI
**Decision.** A single-file Streamlit app that only calls `pipeline.run()`.
**Why.** Fastest way to a clean demo in a 2-hour budget; no business logic in
the UI, so it can be replaced by a FastAPI service later.

## ADR-011 – Output = exact required schema + `audit`
**Decision.** The required keys are emitted exactly as specified; all
explainability data is under one extra `audit` key (omittable with
`--strict-schema`).
**Why.** Downstream consumers relying on the contract are not broken, and
reviewers still get full traceability.

---

## ADR-012 – Classify documents by header keywords only
**Context.** Clinical notes mention CT, labs and PFTs in their body, so keyword
matching on the full text would misclassify them.
**Decision.** `ingestion.classify()` looks only at the first 700 characters
(the document title block) and applies ordered regex rules, first match wins.
**Alternatives.** Classify by file name (fragile, names are user-controlled);
ask the LLM (non-deterministic, needs a key).
**Consequences.** Deterministic and offline. A document whose title is not in
the first 700 characters becomes `unknown`; extractors must tolerate that.

---

## ADR-013 – Rules extractor: label-anchored patterns on every document, line as evidence
**Context.** Documents differ in layout, and some PDFs have glyph artefacts
(e.g. "ProviderD:avid Chen" in the notes) and wrapped sentences.
**Decision.** `RulesExtractor` runs all field groups on every document instead
of switching on `doc_type`; each pattern is anchored to a label or phrase, so a
field is `None` where the document does not state it. Evidence is the full
source line containing the match (always a verbatim quote, so grounding works
the same as for LLM output). Main nodule = first size followed by "nodule" in
the same sentence; FEV1/DLCO prefer the pre-bronchodilator table row.
**Alternatives.** One extractor per doc type (more code, same patterns repeated).
**Consequences.** New layouts need new patterns; coverage beyond the sample
case is explicitly not claimed (ADR-005). Procedure rationale is a concatenation
of matched sentences/bullets, not a summary.

---

## ADR-014 – Consolidation and checks are table/registry driven
**Context.** Source priority (ARCHITECTURE §4) and the consistency checks (§5)
are policy that will change; the flags must not leak PHI.
**Decision.** `consolidation.PRIORITY` is a dict of field → ordered doc types
(unlisted types rank last, stable by input order); fields that combine sources
(max malignancy risk, any-true tissue sampling, union of pending items) are
`MERGERS` functions. `stated_age` and `document_date` are observed per document
but never consolidated. Each check is a class registered in `DEFAULT_CHECKS`;
the six "do documents agree?" checks share one base class. Flag messages name
fields and documents, never values.
**Alternatives.** if/else per field (violates Open/Closed); one function holding
all checks.
**Consequences.** `CPT_ADDITIONAL_LOBE_UNSUPPORTED` is a proxy: it fires when
the documents show fewer than two distinct lobes for the nodule (secondary
benign nodules are not extracted). `AGE_INCONSISTENT` compares each document's
stated age with the age at that document's own date.

---

## ADR-015 – Criteria semantics: Lung-RADS is required; numbers beat prose; defects beat gaps
**Context.** ARCHITECTURE §6 states `SUSPICIOUS_NODULE` as "Lung-RADS suspicious
OR risk ≥ 65%", but the required negative scenario "missing Lung-RADS →
MANUAL_REVIEW" cannot hold if a 71% risk alone passes.
**Decision.** The Lung-RADS category must be documented (else `UNKNOWN`); once
present, the criterion passes on a suspicious category or a risk ≥ threshold.
Within a criterion a definite defect (`FAIL`) outranks missing data (`UNKNOWN`).
In `NO_CONTRAINDICATION`, numeric INR/PTT always decide; an explicit "coagulation
normal" statement only fills a missing number, never overrides an abnormal one.
`coagulation_status()` is public so the report can reuse the same sub-check.
The engine returns `MANUAL_REVIEW` when no criteria are configured.
**Alternatives.** Pure OR rule (breaks the negative scenario); letting the
generic "normal" statement win over INR 2.0 (unsafe).
**Consequences.** A case with high modelled risk but no radiology category is
reviewed by a human – deliberately conservative.

---

## ADR-016 – Pipeline seams: `review(extractions)`, explainer receives results and flags
**Context.** Negative scenarios must mutate facts without re-reading PDFs, and
an LLM explainer (task 6) needs the same inputs as the template one.
**Decision.** `Pipeline.run(documents)` = extract + `Pipeline.review(extractions)`.
`Explainer.explain(facts, decision, results, flags) -> str`. `build_pipeline`
is the only place choosing concrete classes; `mode="llm"` raises until task 6.
The CLI exits 0 for both statuses (MANUAL_REVIEW is a valid outcome) and 1 on
`PAReviewError`; it never prints document text. `audit` holds run info
(extractor, explainer, fallbacks, documents), criteria, flags, blocking reasons
and per-field evidence. `coagulation_status` in the summary comes from
`criteria.coagulation_status`, the same sub-check the criterion uses.
**Consequences.** Fallback to rules/template on LLM failure plugs into
`build_pipeline`/`Pipeline` in task 6 without changing callers.

---

## ADR-017 – LLM path: where fallbacks live, what grounding drops, what the LLM may write
**Context.** The LLM can fail (outage, truncation, invalid JSON), hallucinate, or
word a reason that contradicts the decision. Task 6 also asks `LLMExplainer` to
fall back to the template, while CLAUDE.md requires every fallback to be recorded.
**Decision.**
- Fallbacks are owned by the `Pipeline`, not by the LLM classes: `LLMExtractor`
  raises `LLMError`/`ExtractionError`, `LLMExplainer` raises `LLMError`; the
  pipeline switches that document (or the explanation) to rules/template and
  appends `{stage, from, to, reason, document}` to `audit.fallbacks`. Reasons
  contain exception types only, never request content.
- Grounding runs in `Pipeline.run` on every extraction (LLM and rules). Level 1
  drops a value whose quote is missing or not in the source (`UNGROUNDED_VALUE`,
  minor; dropped critical data → UNKNOWN → MANUAL_REVIEW). A value with no quote
  at all is treated the same: unverifiable. Level 2 (`WEAK_EVIDENCE`, info)
  checks numbers, Lung-RADS/MRN/case id and dates against their own quote but
  never drops; lists and free text are not checked.
- `LLMExplainer` only words APPROVE reasons. MANUAL_REVIEW reasons stay the
  deterministic list of blocking rules (precise, auditable). The LLM receives
  facts and criteria without patient identifiers; its text is rejected if empty,
  over 700 characters, or contradicting the status ("manual review", "denied",
  "cannot approve", ...).
- `source`/`doc_type` are never taken from the model, and are removed from the
  tool schema. `AnthropicClient`: temperature 0, SDK timeout, 2 retries, truncated
  output (`max_tokens`) is an error. Default `max_tokens` is 4096.
- `Settings.anthropic_api_key` is excluded from `repr`; tests force an empty key
  (conftest) so no test can reach the network or read a developer's `.env`.
- `TemplateExplainer` APPROVE text is two sentences (finding + recommendation,
  then why the approach fits); flags and rationale paste live in `audit` only.
**Alternatives.** Fallback inside each LLM class (loses the audit record);
dropping instead of flagging weak evidence (too aggressive on terse rules quotes).
**Consequences.** An LLM that omits quotes degrades safely to MANUAL_REVIEW
rather than approving on unverifiable data.

---

## ADR-018 – Anthropic client: offered (not forced) tool call, no sampling parameters
**Context.** The first live run (task 6b) failed on every extraction: the model
rejects `tool_choice` of type `tool`/`any` (HTTP 400), and the installed SDK's
`messages.create` has no `temperature`.
**Decision.** `call_tool` passes the tool with `tool_choice: auto`; the system prompt says
"call the tool exactly once", and a response without the tool call is an `LLMError`
(→ fallback to rules). No sampling parameters are sent. Reproducibility comes from
Pydantic validation, grounding and the deterministic decision, not from sampling.
**Alternatives.** Structured-output / JSON-schema response format (not needed once
auto worked; revisit if tool-call misses appear); parsing free-text JSON.
**Consequences.** Slightly weaker guarantee that the tool is called, covered by the
fallback and by tests; extraction text may vary between runs, the status cannot.
The explainer prompt now asks for at most two sentences (the reason was ~560 characters).

---

## ADR-019 – UI details: render-only, session state, temp-dir uploads
**Context.** ADR-010 says the UI only calls the pipeline.
**Decision.** `app/streamlit_app.py` calls `build_pipeline(...).run()` and renders
`to_required_json(...)` (including `audit`); all content (criteria, flags, evidence,
fallbacks) comes from the report, nothing is recomputed. The result lives in
`st.session_state` so the download button does not lose it on rerun. Uploaded PDFs
are written to a temporary directory and read by the normal `ingestion.load_files`
(one ingestion path, deleted afterwards). The sidebar shows only whether a key is
configured, never the key. Errors from the pipeline (`PAReviewError`) are shown as
messages, not stack traces. `main()` runs under `if __name__ == "__main__"` so the
module can be imported in tests.
**Consequences.** Smoke-tested with Streamlit's `AppTest` offline (sample case, error
path) plus a direct test of the upload helper; the file-picker widget itself is not
driven by a test.

---

## ADR-020 – Progress reporting is an optional callback, never part of the result
**Context.** LLM runs take seconds and the UI looked frozen.
**Decision.** `Pipeline.run(documents, on_progress=None)` and `review(...)` call a
`Callable[[str], None]` with stage messages (file names and stage names only, no
document content). `None` is a no-op. The callback is wrapped so that an exception
inside it is ignored: a broken UI hook can never change a review. The core imports
nothing from the UI; the CLI (`--verbose`, stderr) and Streamlit (`st.status`) are
just two observers. The UI sets a `pending` flag via a button callback, renders the
buttons disabled, runs inside the status box, stores result/log/label in session
state and calls `st.rerun()` so the buttons come back enabled; the finished status
box is replayed collapsed from the stored log.
**Alternatives.** Generator/yield events (changes every caller), logging handlers
(couples UI to logging config), a progress object in the report (mixes concerns).
**Consequences.** Swallowed callback errors are invisible; acceptable because progress
is cosmetic and must not affect the decision.

---

## ADR-021 – UI polish is presentation-only; colours via Streamlit built-ins
**Context.** The demo should look like a calm clinical tool without any new logic.
**Decision.** Only `app/` and `.streamlit/config.toml` change. Theme (primary `#0F6E8C`,
light background) lives in the config file; status colours use Streamlit's own
elements (`st.success` green / `st.warning` amber banner, `:color-badge[...]` markdown
for PASS/FAIL/UNKNOWN and material/minor/info) instead of custom CSS/HTML, so there is
no `unsafe_allow_html`. Layout: banner + reason, metrics row, criteria cards, flags,
then tabs (Summary, Evidence, Run details, JSON). The footer is text only (author name
from the git config, no logos or brand assets). The UI still renders the report verbatim.
**Consequences.** Less pixel control than custom CSS, but robust across Streamlit
versions and testable with `AppTest` (metrics, badges, tabs, banners are asserted).

---

## ADR-022 – Reference outputs: rules mode is the reproducible deliverable; LLM output kept separately
**Context.** The deliverable needs the full output for the case, but reviewers may run
without an API key and LLM text varies between runs (ADR-018).
**Decision.** `output/output.json` and `output/output_strict.json` are produced in
`--mode rules` (deterministic, equal to what the golden test checks);
`output/output_llm.json` is the live Claude run, kept as evidence of the LLM path.
The extraction prompt now asks for evidence quotes that are complete clauses (about
6+ words) that may span a line break; grounding already normalises whitespace and
newlines, so such quotes still match.
**Consequences.** The two modes give the same status and fields; only the reason text
and evidence quotes differ. Regenerating `output_llm.json` needs a key and changes wording.

---

## ADR-023 – Publication: the case documents and private notes stay out of the repository
**Context.** The repository will be public. The five case PDFs and the assignment text are
the assignment author's material; the interview notes are personal.
**Decision.** The PDFs are git-ignored (`data/**/*.pdf`, with a tracked `data/<case>/README.md`
saying where to put them); the assignment summary is replaced by a problem statement in the
README; the notes live outside the repo (`../interview_notes/`). Tests that need the PDFs use
the `case_dir` / `case_docs` fixtures in `tests/conftest.py` and skip with a clear message
when the five files are missing; every other test still runs. The files were also removed from
the whole git history (`git filter-repo`), after a full backup outside the repository.
**Alternatives.** Keep the PDFs in the repo (not ours to publish); synthetic substitute
documents (would not be the real case).
**Consequences.** A reviewer must copy the PDFs in to run the sample (README "For reviewers");
the PDF-based tests expect the original file names, while the CLI and UI do not depend on names.
Commit hashes changed with the history rewrite.
