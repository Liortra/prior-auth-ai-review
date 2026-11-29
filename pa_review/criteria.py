"""Approval criteria (ARCHITECTURE section 6): one class per assignment rule.

Each criterion returns PASS, FAIL or UNKNOWN. Missing data is UNKNOWN, never an
exception and never a PASS (ADR-006). Thresholds come from ``config``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import ClassVar, Literal, Protocol

from pa_review.config import Thresholds
from pa_review.models import CaseFacts, CheckResult, CheckStatus

CoagulationStatus = Literal["Normal", "Abnormal", "Unknown"]


class Criterion(Protocol):
    """One approval rule evaluated over the consolidated case facts."""

    id: str
    description: str

    def evaluate(self, facts: CaseFacts, thresholds: Thresholds) -> CheckResult: ...


# --- helpers -----------------------------------------------------------------------------


def _number(facts: CaseFacts, field: str) -> float | None:
    value = facts.get(field)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _strings(facts: CaseFacts, field: str) -> list[str]:
    value = facts.get(field)
    return [str(v) for v in value] if isinstance(value, list) else []


def _quotes(facts: CaseFacts, *fields: str) -> list[str]:
    """Evidence quotes ('source: line') for the given fields, in order, without duplicates."""
    found = [f"{o.source}: {o.evidence}" for field in fields for o in facts.observations.get(field, []) if o.evidence]
    return list(dict.fromkeys(found))


def _result(criterion: _BaseCriterion, status: CheckStatus, detail: str, facts: CaseFacts, *fields: str) -> CheckResult:
    return CheckResult(
        id=criterion.id,
        description=criterion.description,
        status=status,
        detail=detail,
        evidence=_quotes(facts, *fields),
    )


class _BaseCriterion:
    id: ClassVar[str]
    description: ClassVar[str]


# --- criteria ------------------------------------------------------------------------------


class SuspiciousNodule(_BaseCriterion):
    """Criterion 1: a documented nodule that is suspicious by Lung-RADS category or malignancy risk."""

    id = "SUSPICIOUS_NODULE"
    description = "Suspicious nodule requiring work-up"
    _FIELDS = ("nodule_size", "nodule_location", "lung_rads", "malignancy_risk_text")

    def evaluate(self, facts: CaseFacts, thresholds: Thresholds) -> CheckResult:
        documented = any(facts.get(f) is not None for f in ("nodule_size", "nodule_max_diameter_mm", "nodule_location"))
        lung_rads = str(facts.get("lung_rads") or "").upper()
        risk = _number(facts, "malignancy_risk_percent")

        def result(status: CheckStatus, detail: str) -> CheckResult:
            return _result(self, status, detail, facts, *self._FIELDS)

        if not documented:
            return result(CheckStatus.UNKNOWN, "No pulmonary nodule is documented")
        if not lung_rads:
            return result(CheckStatus.UNKNOWN, "Lung-RADS category is not documented")
        if lung_rads in thresholds.SUSPICIOUS_LUNG_RADS:
            return result(CheckStatus.PASS, f"Lung-RADS {lung_rads} is in the suspicious range")
        if risk is not None and risk >= thresholds.HIGH_RISK_MALIGNANCY_PERCENT:
            detail = (
                f"Malignancy risk {risk:g}% >= {thresholds.HIGH_RISK_MALIGNANCY_PERCENT:g}% (Lung-RADS {lung_rads})"
            )
            return result(CheckStatus.PASS, detail)
        if risk is None:
            return result(
                CheckStatus.UNKNOWN, f"Lung-RADS {lung_rads} is not suspicious and no malignancy risk is given"
            )
        return result(CheckStatus.FAIL, f"Lung-RADS {lung_rads} and malignancy risk {risk:g}% are below the thresholds")


class TissueSamplingRecommended(_BaseCriterion):
    """Criterion 2: a clinical document recommends tissue sampling."""

    id = "TISSUE_SAMPLING_RECOMMENDED"
    description = "Medical recommendation for tissue sampling"

    def evaluate(self, facts: CaseFacts, thresholds: Thresholds) -> CheckResult:
        recommended = facts.get("tissue_sampling_recommended")
        if recommended is True:
            status, detail = CheckStatus.PASS, "Tissue sampling is recommended in the clinical documents"
        elif recommended is False:
            status, detail = CheckStatus.FAIL, "Documents state that tissue sampling is not recommended"
        else:
            status, detail = CheckStatus.UNKNOWN, "No document states a tissue-sampling recommendation"
        return _result(self, status, detail, facts, "tissue_sampling_recommended")


class ProcedureMatchesFindings(_BaseCriterion):
    """Criterion 3: bronchoscopic biopsy with biopsy CPT, nodule ICD-10 and a documented rationale."""

    id = "PROCEDURE_MATCHES_FINDINGS"
    description = "Procedure fits the findings and the patient"
    _BRONCHOSCOPIC = re.compile(r"bronchosc|transbronchial", re.IGNORECASE)
    _BIOPSY = re.compile(r"biops", re.IGNORECASE)

    def evaluate(self, facts: CaseFacts, thresholds: Thresholds) -> CheckResult:
        procedure = str(facts.get("procedure") or "")
        cpt, icd = _strings(facts, "cpt_codes"), _strings(facts, "icd10_codes")
        rationale = facts.get("procedure_rationale")
        missing: list[str] = []
        wrong: list[str] = []
        if not procedure:
            missing.append("procedure")
        elif not (self._BRONCHOSCOPIC.search(procedure) and self._BIOPSY.search(procedure)):
            wrong.append("procedure is not a bronchoscopic lung biopsy")
        if not cpt:
            missing.append("CPT codes")
        elif not thresholds.BIOPSY_CPT.intersection(cpt):
            wrong.append(f"no biopsy CPT code ({', '.join(sorted(thresholds.BIOPSY_CPT))})")
        if not icd:
            missing.append("ICD-10 codes")
        elif not thresholds.NODULE_ICD.intersection(icd):
            wrong.append(f"no nodule ICD-10 code ({', '.join(sorted(thresholds.NODULE_ICD))})")
        if not rationale:
            missing.append("rationale for the approach")
        fields = ("procedure", "cpt_codes", "icd10_codes", "procedure_rationale")
        if wrong:
            return _result(self, CheckStatus.FAIL, "; ".join(wrong), facts, *fields)
        if missing:
            return _result(self, CheckStatus.UNKNOWN, f"Not documented: {', '.join(missing)}", facts, *fields)
        detail = "Bronchoscopic biopsy with biopsy CPT and nodule ICD-10 codes; approach rationale documented"
        return _result(self, CheckStatus.PASS, detail, facts, *fields)


def coagulation_status(facts: CaseFacts, thresholds: Thresholds) -> CoagulationStatus:
    """Coagulation sub-check: numeric INR/PTT decide; an explicit 'normal' statement fills gaps."""
    inr, ptt = _number(facts, "inr"), _number(facts, "ptt_seconds")
    if (inr is not None and inr > thresholds.MAX_INR) or (ptt is not None and ptt > thresholds.MAX_PTT_SECONDS):
        return "Abnormal"
    stated_normal = facts.get("coagulation_normal") is True
    if (inr is not None or stated_normal) and (ptt is not None or stated_normal):
        return "Normal"
    return "Unknown"


class NoContraindication(_BaseCriterion):
    """Criterion 4: coagulation, platelets and FEV1 within the configured safety limits."""

    id = "NO_CONTRAINDICATION"
    description = "Pre-procedure tests show no clear contraindication"

    def evaluate(self, facts: CaseFacts, thresholds: Thresholds) -> CheckResult:
        t = thresholds
        platelets, fev1 = _number(facts, "platelets_k"), _number(facts, "fev1_percent")
        failed: list[str] = []
        unknown: list[str] = []
        coag = coagulation_status(facts, t)
        if coag == "Abnormal":
            failed.append(
                f"coagulation abnormal (INR {facts.get('inr')}, PTT {facts.get('ptt_seconds')}; "
                f"limits {t.MAX_INR:g} / {t.MAX_PTT_SECONDS:g} s)"
            )
        elif coag == "Unknown":
            unknown.append("coagulation (INR/PTT)")
        if platelets is None:
            unknown.append("platelet count")
        elif platelets < t.MIN_PLATELETS_K:
            failed.append(f"platelets {platelets:g}k < {t.MIN_PLATELETS_K:g}k")
        if fev1 is None:
            unknown.append("FEV1")
        elif fev1 < t.MIN_FEV1_PERCENT:
            failed.append(f"FEV1 {fev1:g}% < {t.MIN_FEV1_PERCENT:g}%")
        fields = ("inr", "ptt_seconds", "coagulation_normal", "platelets_k", "fev1_percent")
        if failed:
            return _result(self, CheckStatus.FAIL, "Contraindication: " + "; ".join(failed), facts, *fields)
        if unknown:
            return _result(self, CheckStatus.UNKNOWN, f"Not documented: {', '.join(unknown)}", facts, *fields)
        detail = f"INR/PTT normal, platelets {platelets:g}k, FEV1 {fev1:g}% (all within limits)"
        return _result(self, CheckStatus.PASS, detail, facts, *fields)


DEFAULT_CRITERIA: Sequence[Criterion] = (
    SuspiciousNodule(),
    TissueSamplingRecommended(),
    ProcedureMatchesFindings(),
    NoContraindication(),
)
