# Architecture

## 1. Overview

The system is a **linear pipeline** of small, single-purpose stages. Each stage
consumes and produces only the Pydantic types in `pa_review/models.py`, so a
stage can be replaced or tested in isolation.

```mermaid
flowchart LR
    A[PDF files] --> B[Ingestion<br/>text + doc_type]
    B --> C{Extractor<br/>Strategy}
    C -->|API key| C1[LLMExtractor<br/>Claude tool-use]
    C -->|no key / LLM error| C2[RulesExtractor<br/>regex]
    C1 --> G[Grounding check<br/>quotes exist in source?]
    G --> D[Consolidation<br/>CaseFacts]
    C2 --> D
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

| Stage | Module | Input → Output | LLM? |
|---|---|---|---|
| Ingestion | `ingestion.py` | `Path[]` → `Document[]` | No |
| Extraction | `extraction/` | `Document` → `DocExtraction` (one per doc) | Optional |
| Grounding | `extraction/grounding.py` | `DocExtraction` + `Document` → `DocExtraction` + `Flag[]` | No |
| Consolidation | `consolidation.py` | `DocExtraction[]` → `CaseFacts` | No |
| Consistency | `consistency.py` | `CaseFacts` → `Flag[]` | No |
| Criteria | `criteria.py` | `CaseFacts` → `CheckResult[]` | No |
| Decision | `decision.py` | `CheckResult[]` + `Flag[]` → `Decision` | **Never** |
| Explanation | `explanation.py` | facts + decision → `reason: str` | Optional |
| Report | `report.py` | all of the above → `CaseReport` → JSON | No |

## 2. Design patterns used

| Pattern | Where | Why |
|---|---|---|
| Pipeline | `pipeline.py` | Clear stages, each testable and replaceable |
| Strategy + Protocol | `Extractor`, `Explainer`, `LLMClient` | Swap LLM/rules without touching callers |
| Factory | `pipeline.build_pipeline(settings)` | One place decides concrete classes (API key present?) |
| Dependency Injection | `Pipeline.__init__(extractor, explainer, ...)` | Tests inject fakes; no network in tests |
| Adapter | `llm_client.py` | Isolates the Anthropic SDK; easy to switch provider (Bedrock/Azure) |
| Specification / Rule objects | `criteria.py`, `consistency.py` | One class per rule, registered in a list → Open/Closed |
| Fallback | pipeline | LLM failure degrades to rules/template, recorded in `audit` |

## 3. Extraction

- **Per-document**: each document is extracted separately into a
  `DocExtraction`. This keeps provenance (which document said what) and makes
  cross-document comparison possible.
- **LLM mode**: Claude is called with a forced tool whose `input_schema` is
  `DocExtraction.model_json_schema()`; output is validated by Pydantic.
  `temperature=0`. Prompt rules: only facts stated in this document, null if
  absent, verbatim evidence quote per field.
- **Grounding**: every evidence quote is checked (whitespace/case-normalised
  substring) against the source text. An ungrounded value is dropped and a
  `MINOR` flag `UNGROUNDED_VALUE` is raised. Dropping a decision-critical value
  leads to `UNKNOWN` downstream → `MANUAL_REVIEW` (fail-safe).
- **Rules mode**: regex patterns per field, tuned to the sample document
  layout. Used when no API key exists, on LLM failure, and as a test baseline.

## 4. Consolidation – source priority

When several documents state the same field, the value from the most
authoritative source is chosen. All observations are kept for checks and audit.

| Fields | Priority (first non-null wins) |
|---|---|
| case_id, patient_name, date_of_birth, requesting_provider, procedure, cpt_codes, icd10_codes, requested_date, facility | prior_auth_form → clinical_notes → others |
| mrn | clinical_notes → lab_results → ct_report → pft → others |
| nodule_location, nodule_size, nodule_max_diameter_mm, nodule_characteristics, lung_rads | ct_report → clinical_notes → prior_auth_form |
| suv_max | pet_report → clinical_notes → prior_auth_form |
| malignancy_risk_percent / _text | clinical_notes → prior_auth_form (max value) |
| fev1_percent, dlco_percent | pft → clinical_notes → prior_auth_form |
| pt_seconds, inr, ptt_seconds, platelets_k, coagulation_normal | lab_results → clinical_notes |
| procedure_rationale | clinical_notes → prior_auth_form |
| tissue_sampling_recommended | **any** source True → True |
| pending_items | union of all sources |

## 5. Consistency checks (`consistency.py`)

| Code | Rule | Severity |
|---|---|---|
| `PATIENT_IDENTITY_MISMATCH` | name / DOB / MRN differ between documents | material |
| `NODULE_SIZE_MISMATCH` | max diameter differs by > `NODULE_SIZE_TOLERANCE_MM` | material |
| `NODULE_LOCATION_MISMATCH` | lobe differs between documents | material |
| `LUNG_RADS_MISMATCH` | category differs | material |
| `PFT_MISMATCH` | FEV1 or DLCO differ by > `PFT_TOLERANCE_POINTS` | material |
| `SUV_MISMATCH` | SUVmax values differ | material |
| `PET_REPORT_MISSING` | SUVmax documented but no PET report attached | minor |
| `CPT_ADDITIONAL_LOBE_UNSUPPORTED` | 31632 requested but suspicious target in one lobe only | minor |
| `CPT_NAVIGATION_CODE_MISSING` | robotic/navigational procedure without +31627 | minor |
| `AGE_INCONSISTENT` | stated age ≠ age computed from DOB at document date | minor |
| `PENDING_PREPROCEDURE_ITEMS` | items documented as not yet done (e.g. EKG) | info |
| `UNGROUNDED_VALUE` | LLM value whose quote is not in the source | minor |

## 6. Approval criteria (`criteria.py`)

Each criterion returns `PASS`, `FAIL` or `UNKNOWN` with detail and evidence.
Inside a criterion FAIL outranks UNKNOWN. An empty criteria list yields MANUAL_REVIEW.
Thresholds come from `config.py`.

| ID | Assignment rule | Implementation |
|---|---|---|
| `SUSPICIOUS_NODULE` | Suspicious nodule requiring work-up | nodule documented AND Lung-RADS category documented (else UNKNOWN), then Lung-RADS ∈ {4A, 4B, 4X} OR malignancy risk ≥ `HIGH_RISK_MALIGNANCY_PERCENT` (ADR-015) |
| `TISSUE_SAMPLING_RECOMMENDED` | Medical recommendation for tissue sampling | `tissue_sampling_recommended` is True in at least one clinical source |
| `PROCEDURE_MATCHES_FINDINGS` | Procedure fits findings and patient | procedure is a bronchoscopic lung biopsy AND CPT has a biopsy code (31628/31629) AND ICD has a nodule code (R91.1/R91.8) AND a rationale for the approach is documented |
| `NO_CONTRAINDICATION` | Pre-procedure tests show no clear contraindication | INR ≤ `MAX_INR`, platelets ≥ `MIN_PLATELETS_K`, PTT ≤ `MAX_PTT_SECONDS`, FEV1 ≥ `MIN_FEV1_PERCENT`; numeric lab values decide, an explicit "coagulation normal" statement only fills a missing number (ADR-015) |

## 7. Decision engine (`decision.py`)

```
APPROVE        if every criterion == PASS and there is no MATERIAL flag
MANUAL_REVIEW  otherwise; blocking_reasons lists failed/unknown criteria and material flags
```
Minor and info flags never change the status; they are returned in `audit` for
the human reviewer. The engine contains no clinical knowledge – only this rule.

## 8. Output (`report.py`)

`to_required_json()` emits exactly the assignment schema (key order preserved).
An extra top-level `audit` object holds: extraction mode, model, fallbacks,
criteria results, flags, per-field evidence (`field → [{source, value, quote}]`)
and the list of processed documents. A `--strict-schema` CLI flag omits `audit`.

Field mapping:
- `clinical_summary.finding` = `"Suspicious {lobe} pulmonary nodule"` when `SUSPICIOUS_NODULE` passes, else `"Pulmonary nodule ({lobe})"`.
- `coagulation_status` = `"Normal"` / `"Abnormal"` / `"Unknown"` from the coagulation sub-check.
- Percentages are emitted as int when they are whole numbers (62, not 62.0).

## 9. Non-functional notes
- **PHI**: no document text in logs; in production the LLM must run under a
  BAA / private deployment (e.g. AWS Bedrock in-region). See ADR-009.
- **Determinism**: same input → same status (rules) ; LLM text may vary,
  status cannot.
- **Cost/latency**: 5 extraction calls + 1 explanation call per case; calls are
  independent and can be parallelised (future work).
