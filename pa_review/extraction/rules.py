"""Regex-based offline extractor (ADR-005).

Tuned to the layout of the sample documents: it is the fallback when no LLM is
available and a baseline for tests, not a general-purpose parser. A field is
left ``None`` when its pattern does not match; nothing is ever guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pa_review.models import DocExtraction, Document
from pa_review.normalize import LOBE_ABBREVIATIONS, format_name, lobe_of, to_iso_date

_I = re.IGNORECASE
_M = re.MULTILINE
_NUM = r"(\d+(?:\.\d+)?)"
_DATE = r"(\d{1,2}/\d{1,2}/\d{4}|[A-Z][a-z]+\.? \d{1,2}, \d{4})"

# --- identity / request ------------------------------------------------------
_CASE_ID = re.compile(r"\bPA-\d{4}-\d+\b")
_NAME = re.compile(r"(?:Patient|Beneficiary Name):\s*([A-Z][A-Z'\-]+,\s+[A-Z][A-Z'\-]+(?:\s+[A-Z]\.?(?![A-Za-z]))?)")
_DOB = re.compile(rf"(?:Date of Birth|DOB):\s*{_DATE}", _I)
_MRN = re.compile(r"\bMRN:\s*(\d+)", _I)
_AGE = re.compile(r"\b(\d{2,3})-year-old\b|\bAge:\s*(\d{2,3})\b", _I)
_DOC_DATE = re.compile(rf"(?<!Requested )\b(?:Date Submitted|Exam Date|Test Date|Collection Date|DOS)\s*:\s*{_DATE}")
# Some PDFs overlap the "Provider:" label and the first letter of the name ("ProviderD:avid").
_PROVIDER = re.compile(r"Provider(?:\s+Name)?(D?):\s*([A-Za-z][A-Za-z.\- ]*?,\s*MD)\b")
_PROCEDURE = re.compile(r"Procedure/Service:\s*(.+)")
_CPT_SECTION = re.compile(r"CPT Code\(s\):(.*?)(?=ICD-10|Place of Service|$)", re.S)
_CPT = re.compile(r"\b(\d{5})\b")
_ICD_SECTION = re.compile(r"ICD-10 Diagnosis:(.*?)(?=Place of Service|Facility|$)", re.S)
_ICD = re.compile(r"\b([A-Z]\d{2}\.\d{1,4})\b")
_REQ_DATE = re.compile(rf"Requested DOS:\s*{_DATE}")
_FACILITY = re.compile(r"^Facility:\s*(.+)$", _M)

# --- nodule ------------------------------------------------------------------
# First size that is followed (same sentence) by the word "nodule": skips slice thickness etc.
_NODULE = re.compile(rf"(?P<size>{_NUM}(?:\s*x\s*{_NUM})?\s*mm)\b(?P<desc>[^.\n]{{0,60}}?)\bnodule", _I)
_NODULE_TYPE = re.compile(r"\b(part[- ]solid|ground[- ]glass|solid)\b(?=[^.\n]{0,20}\bnodule)", _I)
_SPICULATED = re.compile(r"\bspiculated\b", _I)
_SOLID_COMPONENT = re.compile(rf"{_NUM}\s*mm solid component", _I)
_SEGMENT = r",?\s+(\w+(?:-\w+)?)\s+segment"
_LUNG_RADS = re.compile(r"Lung-RADS(?:\s+(?:Category|Classification))?\s*:?\s*(?:Category\s+)?([0-4][ABXS]?)\b", _I)
_SUV = re.compile(rf"SUV\s?max\s*(?:of\s*|[:=]\s*)?{_NUM}", _I)
_BROCK = re.compile(rf"Brock[^.\n]{{0,60}}?{_NUM}\s*%", _I)
_MAYO = re.compile(rf"Mayo[^.\n]{{0,60}}?{_NUM}\s*%", _I)

# --- fitness for procedure -----------------------------------------------------
_FEV1_TABLE = re.compile(rf"FEV1\s*\(L\)\s+{_NUM}\s+{_NUM}\s+{_NUM}\s*%")
_FEV1_TEXT = re.compile(rf"FEV1(?!/)[^\n%]{{0,30}}?{_NUM}\s*%\s*pred", _I)
_DLCO_TABLE = re.compile(rf"DLCO\s*\(mL/min/mmHg\)\s+{_NUM}\s+{_NUM}\s+{_NUM}\s*%")
_DLCO_TEXT = re.compile(rf"DLCO(?!/)[^\n%]{{0,20}}?{_NUM}\s*%\s*pred", _I)
_PT = re.compile(rf"^PT\s+{_NUM}\s+seconds", _M)
_INR = re.compile(rf"^INR\s+{_NUM}", _M)
_PTT = re.compile(rf"^PTT\s+{_NUM}\s+seconds", _M)
_PLATELETS = re.compile(rf"^Platelet Count\s+{_NUM}", _M | _I)
_COAG_NORMAL = re.compile(
    r"no evidence of coagulopathy|(?:PT/INR|coagulation(?: studies)?)\s+(?:is |are )?(?:within )?normal", _I
)

# --- clinical reasoning ----------------------------------------------------------
_TISSUE_A = re.compile(r"tissue\s+(?:sampling|diagnosis)\b[^.]{0,30}?\b(?:recommended|required|warranted)", _I)
_TISSUE_B = re.compile(r"\brecommend(?:s|ed)?\b[^.\n]{0,40}\b(?:biopsy|tissue)", _I)
_RATIONALE_BULLET_HEAD = re.compile(r"\bpreferred over\b", _I)
_RATIONALE_SENTENCE = re.compile(r"\bnot accessible\b|\bminimi[sz]ing pneumothorax\b", _I)
_SENTENCE_SPLIT = re.compile(r"(?<=\.)\s+(?=[A-Z])")
_PENDING = re.compile(
    r"^[\s\-]*([A-Za-z][\w /]*?)\s+-\s+(?:to be (?:obtained|done|completed)|pending|not yet \w+)\s*$", _M | _I
)


@dataclass
class _Draft:
    """Mutable accumulator for one extraction: values plus the quote supporting each."""

    text: str
    values: dict[str, object] = field(default_factory=dict)
    evidence: dict[str, str] = field(default_factory=dict)

    def set(self, name: str, value: object, pos: int) -> None:
        """Record a value and the full line of the document that contains ``pos``."""
        self.values[name] = value
        self.evidence[name] = _line_at(self.text, pos)


def _line_at(text: str, pos: int) -> str:
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    return text[start : len(text) if end == -1 else end].strip()


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _identity(d: _Draft) -> None:
    if m := _CASE_ID.search(d.text):
        d.set("case_id", m.group(0), m.start())
    if m := _NAME.search(d.text):
        d.set("patient_name", format_name(m.group(1)), m.start())
    if m := _DOB.search(d.text):
        d.set("date_of_birth", to_iso_date(m.group(1)), m.start())
    if m := _MRN.search(d.text):
        d.set("mrn", m.group(1), m.start())
    if m := _AGE.search(d.text):
        d.set("stated_age", int(m.group(1) or m.group(2)), m.start())
    if m := _DOC_DATE.search(d.text):
        d.set("document_date", to_iso_date(m.group(1)), m.start())


def _request(d: _Draft) -> None:
    if m := _PROVIDER.search(d.text):
        d.set("requesting_provider", f"{m.group(1)}{m.group(2)}".strip(), m.start())
    if m := _PROCEDURE.search(d.text):
        d.set("procedure", m.group(1).strip(), m.start())
    if m := _CPT_SECTION.search(d.text):
        codes = list(dict.fromkeys(_CPT.findall(m.group(1))))
        if codes:
            d.set("cpt_codes", codes, m.start())
    if m := _ICD_SECTION.search(d.text):
        codes = list(dict.fromkeys(_ICD.findall(m.group(1))))
        if codes:
            d.set("icd10_codes", codes, m.start())
    if m := _REQ_DATE.search(d.text):
        d.set("requested_date", to_iso_date(m.group(1)), m.start())
    if m := _FACILITY.search(d.text):
        d.set("facility", m.group(1).strip(), m.start())


def _nodule(d: _Draft) -> None:
    m = _NODULE.search(d.text)
    if m:
        dims = [float(g) for g in (m.group("size").lower().replace("mm", "").split("x")) if g.strip()]
        d.set("nodule_size", m.group("size").strip(), m.start())
        d.set("nodule_max_diameter_mm", max(dims), m.start())
        _nodule_location(d, m)
        _nodule_characteristics(d, m)
    if m := _LUNG_RADS.search(d.text):
        d.set("lung_rads", m.group(1).upper(), m.start())
    if m := _SUV.search(d.text):
        d.set("suv_max", float(m.group(1)), m.start())
    _malignancy_risk(d)


def _nodule_location(d: _Draft, nodule: re.Match[str]) -> None:
    """Lobe near the first nodule mention, plus its segment when the text names one."""
    window_start = nodule.start("desc")
    window = d.text[window_start : nodule.end() + 150]
    lobe = lobe_of(window)
    if not lobe:
        return
    abbr = next((a for a, full in LOBE_ABBREVIATIONS.items() if full == lobe), None)
    lobe_pat = r"\s+".join(re.escape(w) for w in lobe.split())
    any_form = f"(?:{lobe_pat}|\\b{abbr}\\b)" if abbr else lobe_pat
    seg = re.search(any_form + _SEGMENT, d.text, _I)
    where = re.search(any_form, window, _I)
    value = f"{lobe}, {seg.group(1).lower()} segment" if seg else lobe
    d.set("nodule_location", value, window_start + (where.start() if where else 0))


def _nodule_characteristics(d: _Draft, nodule: re.Match[str]) -> None:
    parts: list[str] = []
    kind = _NODULE_TYPE.search(nodule.group("desc") + " nodule") or _NODULE_TYPE.search(d.text)
    if kind:
        parts.append(kind.group(1).lower().replace(" ", "-"))
    if _SPICULATED.search(d.text):
        parts.append("spiculated margins")
    if m := _SOLID_COMPONENT.search(d.text):
        parts.append(f"{m.group(1)} mm solid component")
    if parts:
        d.set("nodule_characteristics", ", ".join(parts), nodule.start())


def _malignancy_risk(d: _Draft) -> None:
    found: list[tuple[str, float, int]] = []
    for label, pattern in (("Brock", _BROCK), ("Mayo", _MAYO)):
        if m := pattern.search(d.text):
            found.append((label, float(m.group(1)), m.start()))
    if found:
        text = ", ".join(f"{label} {value:g}%" for label, value, _ in found)
        d.set("malignancy_risk_percent", max(v for _, v, _ in found), found[0][2])
        d.set("malignancy_risk_text", text, found[0][2])


def _first_percent(d: _Draft, name: str, table: re.Pattern[str], text: re.Pattern[str]) -> None:
    """Prefer the pre-bronchodilator table row (3rd number = % predicted), else prose."""
    if m := table.search(d.text):
        d.set(name, float(m.group(3)), m.start())
    elif m := text.search(d.text):
        d.set(name, float(m.group(1)), m.start())


def _fitness(d: _Draft) -> None:
    _first_percent(d, "fev1_percent", _FEV1_TABLE, _FEV1_TEXT)
    _first_percent(d, "dlco_percent", _DLCO_TABLE, _DLCO_TEXT)
    for name, pattern in (("pt_seconds", _PT), ("inr", _INR), ("ptt_seconds", _PTT), ("platelets_k", _PLATELETS)):
        if m := pattern.search(d.text):
            d.set(name, float(m.group(1)), m.start())
    if m := _COAG_NORMAL.search(d.text):
        d.set("coagulation_normal", True, m.start())


def _reasoning(d: _Draft) -> None:
    if m := _TISSUE_A.search(d.text) or _TISSUE_B.search(d.text):
        d.set("tissue_sampling_recommended", True, m.start())
    _rationale(d)
    items = [(m.group(1).strip(), m.start()) for m in _PENDING.finditer(d.text)]
    if items:
        d.set("pending_items", [name for name, _ in items], items[0][1])


def _rationale(d: _Draft) -> None:
    lines = d.text.splitlines()
    for i, line in enumerate(lines):
        if _RATIONALE_BULLET_HEAD.search(line):
            bullets = []
            for nxt in lines[i + 1 :]:
                if not nxt.lstrip().startswith("-"):
                    break
                bullets.append(nxt.lstrip("- ").strip())
            if bullets:
                head = line.strip().rstrip(":").split(". ")[-1]
                value = f"{head}: {'; '.join(bullets)}"
                d.values["procedure_rationale"] = value
                d.evidence["procedure_rationale"] = line.strip()
                return
    sentences = [s for s in _SENTENCE_SPLIT.split(_collapse(d.text)) if _RATIONALE_SENTENCE.search(s)]
    if sentences:
        d.values["procedure_rationale"] = " ".join(sentences)
        d.evidence["procedure_rationale"] = sentences[0]


class RulesExtractor:
    """Deterministic regex extractor implementing the ``Extractor`` protocol."""

    name = "rules"

    def extract(self, doc: Document) -> DocExtraction:
        """Extract every field whose pattern matches; evidence is the matched line."""
        draft = _Draft(text=doc.text)
        for group in (_identity, _request, _nodule, _fitness, _reasoning):
            group(draft)
        return DocExtraction(source=doc.name, doc_type=doc.doc_type, evidence=draft.evidence, **draft.values)
