from pa_review.consistency import run_checks
from pa_review.consolidation import consolidate
from pa_review.extraction.rules import RulesExtractor
from pa_review.models import Severity


def test_sample_case_flags_match_case_analysis(case_docs):
    extractor = RulesExtractor()
    facts = consolidate([extractor.extract(d) for d in case_docs])
    flags = {f.code: f for f in run_checks(facts)}
    assert {code: f.severity for code, f in flags.items()} == {
        "PET_REPORT_MISSING": Severity.MINOR,
        "CPT_ADDITIONAL_LOBE_UNSUPPORTED": Severity.MINOR,
        "CPT_NAVIGATION_CODE_MISSING": Severity.MINOR,
        "AGE_INCONSISTENT": Severity.MINOR,
        "PENDING_PREPROCEDURE_ITEMS": Severity.INFO,
    }
    assert "05_Pulmonary_Function_Tests.pdf" not in flags["AGE_INCONSISTENT"].sources
