import importlib.util
import sys
from pathlib import Path

from pa_review.models import DocExtraction

_SPEC = importlib.util.spec_from_file_location(
    "compare_modes", Path(__file__).resolve().parents[2] / "scripts" / "compare_modes.py"
)
compare = importlib.util.module_from_spec(_SPEC)
sys.modules["compare_modes"] = compare  # dataclasses need the module registered
_SPEC.loader.exec_module(compare)


def ex(**fields) -> DocExtraction:
    return DocExtraction(source="a.pdf", **fields)


def test_identical_extractions_have_no_rows():
    rows, compared = compare.diff_extractions(ex(inr=1.0, lung_rads="4B"), ex(inr=1.0, lung_rads="4b"))
    assert rows == []
    assert compared == 2


def test_kinds_of_disagreement():
    rules = ex(inr=1.0, mrn="1", cpt_codes=["31629", "31632"])
    llm = ex(inr=1.1, platelets_k=245.0, cpt_codes=["31632", "31629"])
    rows, compared = compare.diff_extractions(rules, llm)
    assert {(r.field, r.kind) for r in rows} == {
        ("inr", "different"),
        ("mrn", "rules only"),
        ("platelets_k", "llm only"),
    }
    assert compared == 4  # list order is ignored


def test_render_reports_counts_and_escapes_pipes():
    rows = [compare.Row("a.pdf", "facility", "A|B", None, "rules only")]
    text = compare.render(rows, 3, "m", [], [])
    assert "disagree: **1**" in text
    assert "A\\|B" in text
    assert "no disagreements" in compare.render([], 0, "m", [], [])
