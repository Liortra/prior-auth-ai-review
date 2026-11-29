"""Cross-document consistency checks (ARCHITECTURE section 5).

One class per check, registered in ``DEFAULT_CHECKS``; adding a check never
touches the runner (Open/Closed). Messages name fields and documents, never
patient values, so flags are safe to log.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import ClassVar, Protocol

from pa_review.config import THRESHOLDS, Thresholds
from pa_review.models import CaseFacts, Flag, Observation, Severity
from pa_review.normalize import age_on, lobe_of


class ConsistencyCheck(Protocol):
    """A rule over CaseFacts that returns zero or more flags."""

    code: str

    def run(self, facts: CaseFacts, thresholds: Thresholds) -> list[Flag]: ...


def _sources(observations: Sequence[Observation]) -> list[str]:
    return list(dict.fromkeys(o.source for o in observations))


class _DisagreementCheck:
    """Base for checks that compare one or more fields across documents."""

    code: ClassVar[str]
    severity: ClassVar[Severity] = Severity.MATERIAL
    fields: ClassVar[tuple[str, ...]]

    def normalize(self, value: object) -> object:
        return value

    def disagree(self, values: list[object], thresholds: Thresholds) -> bool:
        return len(set(values)) > 1

    def run(self, facts: CaseFacts, thresholds: Thresholds) -> list[Flag]:
        differing: list[str] = []
        sources: list[str] = []
        for name in self.fields:
            obs = facts.observations.get(name, [])
            values = [v for v in (self.normalize(o.value) for o in obs) if v is not None]
            if len(values) > 1 and self.disagree(values, thresholds):
                differing.append(name)
                sources.extend(_sources(obs))
        if not differing:
            return []
        message = f"{', '.join(differing)} differ between documents"
        return [Flag(code=self.code, severity=self.severity, message=message, sources=list(dict.fromkeys(sources)))]


def _strings(facts: CaseFacts, field: str) -> list[str]:
    value = facts.get(field)
    return [str(v) for v in value] if isinstance(value, list) else []


def _spread_exceeds(values: list[object], tolerance: float) -> bool:
    numbers = [float(v) for v in values if isinstance(v, int | float)]
    return bool(numbers) and max(numbers) - min(numbers) > tolerance


class PatientIdentityMismatch(_DisagreementCheck):
    """Name, date of birth or MRN differ between documents: the documents may describe different patients."""

    code = "PATIENT_IDENTITY_MISMATCH"
    fields = ("patient_name", "date_of_birth", "mrn")

    def normalize(self, value: object) -> object:
        return re.sub(r"\s+", " ", str(value)).strip().lower()


class NoduleSizeMismatch(_DisagreementCheck):
    """Nodule diameter differs beyond tolerance: the documents may describe different lesions."""

    code = "NODULE_SIZE_MISMATCH"
    fields = ("nodule_max_diameter_mm",)

    def disagree(self, values: list[object], thresholds: Thresholds) -> bool:
        return _spread_exceeds(values, thresholds.NODULE_SIZE_TOLERANCE_MM)


class NoduleLocationMismatch(_DisagreementCheck):
    """The lung lobe of the nodule differs between documents."""

    code = "NODULE_LOCATION_MISMATCH"
    fields = ("nodule_location",)

    def normalize(self, value: object) -> object:
        return lobe_of(str(value))


class LungRadsMismatch(_DisagreementCheck):
    """Lung-RADS category differs between documents (it drives the suspicion criterion)."""

    code = "LUNG_RADS_MISMATCH"
    fields = ("lung_rads",)

    def normalize(self, value: object) -> object:
        return str(value).strip().upper()


class PftMismatch(_DisagreementCheck):
    """FEV1 or DLCO differ beyond tolerance between documents."""

    code = "PFT_MISMATCH"
    fields = ("fev1_percent", "dlco_percent")

    def disagree(self, values: list[object], thresholds: Thresholds) -> bool:
        return _spread_exceeds(values, thresholds.PFT_TOLERANCE_POINTS)


class SuvMismatch(_DisagreementCheck):
    """SUVmax values differ between documents."""

    code = "SUV_MISMATCH"
    fields = ("suv_max",)


class PetReportMissing:
    code = "PET_REPORT_MISSING"

    def run(self, facts: CaseFacts, thresholds: Thresholds) -> list[Flag]:
        obs = facts.observations.get("suv_max", [])
        if not obs or "pet_report" in facts.doc_types_present:
            return []
        message = "SUVmax is cited but no PET report is in the package"
        return [Flag(code=self.code, severity=Severity.MINOR, message=message, sources=_sources(obs))]


class CptAdditionalLobeUnsupported:
    code = "CPT_ADDITIONAL_LOBE_UNSUPPORTED"

    def run(self, facts: CaseFacts, thresholds: Thresholds) -> list[Flag]:
        if thresholds.ADDITIONAL_LOBE_CPT not in _strings(facts, "cpt_codes"):
            return []
        lobes = {lobe_of(str(o.value)) for o in facts.observations.get("nodule_location", [])} - {None}
        if len(lobes) >= 2:
            return []
        message = (
            f"CPT {thresholds.ADDITIONAL_LOBE_CPT} (each additional lobe) is requested "
            "but documents show a suspicious target in one lobe only"
        )
        return [
            Flag(
                code=self.code,
                severity=Severity.MINOR,
                message=message,
                sources=_sources(facts.observations.get("cpt_codes", [])),
            )
        ]


class CptNavigationCodeMissing:
    code = "CPT_NAVIGATION_CODE_MISSING"
    _NAVIGATIONAL = re.compile(r"robotic|navigat", re.IGNORECASE)

    def run(self, facts: CaseFacts, thresholds: Thresholds) -> list[Flag]:
        procedure = str(facts.get("procedure") or "")
        if not self._NAVIGATIONAL.search(procedure) or thresholds.NAVIGATION_CPT in _strings(facts, "cpt_codes"):
            return []
        message = f"Robotic/navigational procedure requested without add-on CPT {thresholds.NAVIGATION_CPT}"
        return [
            Flag(
                code=self.code,
                severity=Severity.MINOR,
                message=message,
                sources=_sources(facts.observations.get("procedure", [])),
            )
        ]


class AgeInconsistent:
    code = "AGE_INCONSISTENT"

    def run(self, facts: CaseFacts, thresholds: Thresholds) -> list[Flag]:
        dob = facts.get("date_of_birth")
        if not isinstance(dob, str):
            return []
        dates = {o.source: str(o.value) for o in facts.observations.get("document_date", [])}
        bad = [
            o.source
            for o in facts.observations.get("stated_age", [])
            if o.source in dates and o.value != age_on(dob, dates[o.source])
        ]
        if not bad:
            return []
        message = "Stated age does not match the age computed from date of birth at the document date"
        return [Flag(code=self.code, severity=Severity.MINOR, message=message, sources=bad)]


class PendingPreprocedureItems:
    code = "PENDING_PREPROCEDURE_ITEMS"

    def run(self, facts: CaseFacts, thresholds: Thresholds) -> list[Flag]:
        items = _strings(facts, "pending_items")
        if not items:
            return []
        message = f"Pre-procedure items not yet done: {', '.join(items)}"
        return [
            Flag(
                code=self.code,
                severity=Severity.INFO,
                message=message,
                sources=_sources(facts.observations.get("pending_items", [])),
            )
        ]


DEFAULT_CHECKS: list[ConsistencyCheck] = [
    PatientIdentityMismatch(),
    NoduleSizeMismatch(),
    NoduleLocationMismatch(),
    LungRadsMismatch(),
    PftMismatch(),
    SuvMismatch(),
    PetReportMissing(),
    CptAdditionalLobeUnsupported(),
    CptNavigationCodeMissing(),
    AgeInconsistent(),
    PendingPreprocedureItems(),
]


def run_checks(
    facts: CaseFacts,
    checks: Sequence[ConsistencyCheck] = DEFAULT_CHECKS,
    thresholds: Thresholds = THRESHOLDS,
) -> list[Flag]:
    """Run every check and return all flags in registration order."""
    return [flag for check in checks for flag in check.run(facts, thresholds)]
