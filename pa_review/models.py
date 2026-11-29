"""Domain contract for the prior-authorization review pipeline.

These models are the ONLY data passed between pipeline stages:

    Document --(Extractor)--> DocExtraction --(Consolidator)--> CaseFacts
    CaseFacts --(ConsistencyChecks)--> list[Flag]
    CaseFacts + Flags --(DecisionEngine)--> list[CheckResult] + Decision
    everything --(ReportBuilder)--> CaseReport  (serialised to the required JSON)

Changing a field here is an architectural change: update docs/ARCHITECTURE.md.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Ingestion
# ---------------------------------------------------------------------------

DocType = Literal[
    "prior_auth_form",
    "clinical_notes",
    "ct_report",
    "pet_report",
    "lab_results",
    "pft",
    "unknown",
]


class Document(BaseModel):
    """One source file after text extraction."""

    name: str
    doc_type: DocType
    text: str


# ---------------------------------------------------------------------------
# Extraction (one per document)
# ---------------------------------------------------------------------------


class DocExtraction(BaseModel):
    """Facts stated in ONE document.

    Every field is optional: ``None`` means "this document does not state it".
    Extractors must never infer or guess a value. This model's JSON schema is
    also the tool schema sent to the LLM, so the descriptions are prompts.
    """

    source: str = Field("", description="File name of the source document (set by the pipeline)")
    doc_type: DocType = "unknown"

    # --- request / identity -------------------------------------------------
    case_id: str | None = Field(None, description="Prior-auth tracking number, e.g. 'PA-2025-847291'")
    patient_name: str | None = Field(None, description="Patient name formatted 'First M. Last'")
    date_of_birth: str | None = Field(None, description="ISO date YYYY-MM-DD")
    mrn: str | None = Field(None, description="Medical record number, digits only")
    stated_age: int | None = Field(None, description="Patient age exactly as written in the document")
    document_date: str | None = Field(None, description="Date of the document or exam, ISO YYYY-MM-DD")
    requesting_provider: str | None = Field(None, description="Requesting/treating physician, e.g. 'David Chen, MD'")
    procedure: str | None = Field(None, description="Requested procedure name, only if the document is a request")
    cpt_codes: list[str] = Field(default_factory=list, description="Requested CPT codes, 5 digits each")
    icd10_codes: list[str] = Field(default_factory=list, description="ICD-10 diagnosis codes, e.g. 'R91.1'")
    requested_date: str | None = Field(None, description="Requested date of service, ISO YYYY-MM-DD")
    facility: str | None = Field(None, description="Facility where the procedure will be performed")

    # --- nodule ------------------------------------------------------------
    nodule_location: str | None = Field(None, description="e.g. 'right upper lobe, posterior segment'")
    nodule_size: str | None = Field(None, description="Most precise size as written, e.g. '18 x 15 mm'")
    nodule_max_diameter_mm: float | None = Field(None, description="Largest dimension of the main nodule in mm")
    nodule_characteristics: str | None = Field(
        None, description="Morphology, e.g. 'part-solid, spiculated margins, 12 mm solid component'"
    )
    lung_rads: str | None = Field(None, description="Lung-RADS category, e.g. '4B'")
    suv_max: float | None = Field(None, description="PET-CT SUVmax of the nodule")
    malignancy_risk_percent: float | None = Field(
        None, description="Highest documented probability of malignancy, in percent"
    )
    malignancy_risk_text: str | None = Field(None, description="e.g. 'Brock 68%, Mayo 71%'")

    # --- fitness for procedure --------------------------------------------
    fev1_percent: float | None = Field(None, description="FEV1 % predicted, pre-bronchodilator")
    dlco_percent: float | None = Field(None, description="DLCO % predicted")
    pt_seconds: float | None = Field(None, description="Prothrombin time in seconds")
    inr: float | None = Field(None, description="INR value")
    ptt_seconds: float | None = Field(None, description="PTT in seconds")
    platelets_k: float | None = Field(None, description="Platelet count in x10^3/uL")
    coagulation_normal: bool | None = Field(
        None, description="True only if the document explicitly states coagulation is normal"
    )

    # --- clinical reasoning -------------------------------------------------
    tissue_sampling_recommended: bool | None = Field(
        None, description="True if the document recommends biopsy / tissue diagnosis"
    )
    procedure_rationale: str | None = Field(
        None, description="Why this specific procedure/approach was chosen over alternatives"
    )
    pending_items: list[str] = Field(
        default_factory=list, description="Pre-procedure items documented as not yet done, e.g. 'EKG'"
    )

    # --- provenance ----------------------------------------------------------
    evidence: dict[str, str] = Field(
        default_factory=dict,
        description="Map of field name -> short VERBATIM quote from the document that supports the value",
    )


# ---------------------------------------------------------------------------
# Consolidation (one per case)
# ---------------------------------------------------------------------------


class Observation(BaseModel):
    """One value for one field, as reported by one document."""

    source: str
    value: object
    evidence: str | None = None


class CaseFacts(BaseModel):
    """The single consolidated view of the case.

    ``values`` holds the chosen value per field (see source-priority rules in
    docs/ARCHITECTURE.md). ``observations`` keeps every value seen in every
    document so consistency checks can compare them and the report can cite them.
    """

    values: dict[str, object] = Field(default_factory=dict)
    observations: dict[str, list[Observation]] = Field(default_factory=dict)
    doc_types_present: list[DocType] = Field(default_factory=list)

    def get(self, field: str, default: object = None) -> object:
        return self.values.get(field, default)


# ---------------------------------------------------------------------------
# Validation and decision
# ---------------------------------------------------------------------------


class Severity(str, Enum):
    """How much an inconsistency matters for the decision."""

    MATERIAL = "material"  # blocks auto-approval -> MANUAL_REVIEW
    MINOR = "minor"  # reported to the reviewer, does not block
    INFO = "info"  # context only


class Flag(BaseModel):
    """A data-quality / consistency finding."""

    code: str
    severity: Severity
    message: str
    sources: list[str] = Field(default_factory=list)


class CheckStatus(str, Enum):
    """Outcome of one criterion; UNKNOWN (missing data) blocks approval like FAIL."""

    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"  # required data missing -> treated like FAIL (fail-safe)


class CheckResult(BaseModel):
    """Outcome of one approval criterion."""

    id: str
    description: str
    status: CheckStatus
    detail: str
    evidence: list[str] = Field(default_factory=list)


class Status(str, Enum):
    """Final recommendation. There is deliberately no DENY."""

    APPROVE = "APPROVE"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class Decision(BaseModel):
    """Deterministic outcome plus the reasons that blocked approval."""

    status: Status
    blocking_reasons: list[str] = Field(default_factory=list)


class Recommendation(BaseModel):
    """The recommendation block of the required output."""

    status: Status
    reason: str


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


class CaseReport(BaseModel):
    """Full pipeline result.

    ``to_required_json()`` (implemented in report.py) must emit exactly the
    schema from the assignment; everything else goes under ``audit``.
    """

    case_id: str | None
    patient: dict[str, str | None]
    request: dict[str, object]
    clinical_summary: dict[str, object]
    recommendation: Recommendation
    audit: dict[str, object] = Field(default_factory=dict)
