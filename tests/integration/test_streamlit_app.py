"""Smoke tests for the UI with Streamlit's AppTest (offline: the key is blanked by conftest)."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[2] / "app" / "streamlit_app.py")


def _app() -> AppTest:
    return AppTest.from_file(APP, default_timeout=60).run()


def _click(at: AppTest, label: str) -> AppTest:
    next(b for b in at.button if b.label == label).click()
    return at.run()


def test_initial_page_shows_no_result():
    at = _app()
    assert not at.exception
    assert not at.success and not at.warning
    assert any("not set" in m.value for m in at.sidebar.markdown)
    assert at.title[0].value == "Prior Authorization AI Review"
    page = " ".join(m.value for m in at.markdown)
    assert "Robotic-assisted transbronchial lung biopsy" in page
    assert any("deterministic rules decide" in c.value for c in at.caption)
    assert [e.label for e in at.expander] == ["How it works"]
    assert any("Demo on synthetic data" in i.value for i in at.sidebar.info)
    assert any(c.value.startswith("Built by Lior") and "Harel AI Engineer" in c.value for c in at.caption)


def test_sample_case_renders_approve_and_details():
    at = _click(_app(), "Use sample case")
    assert not at.exception
    assert [s.value for s in at.success] == ["## ✅ APPROVE"]  # green banner
    assert not at.warning
    text = " ".join(m.value for m in at.markdown)
    assert "✅ **Suspicious Nodule**" in text  # criteria card
    assert ":green-badge[PASS]" in text
    assert ":orange-badge[MINOR] `PET_REPORT_MISSING`" in text  # coloured severity badge
    assert ":gray-badge[INFO] `PENDING_PREPROCEDURE_ITEMS`" in text
    assert ":red-badge[" not in text  # no material flag in the sample case
    metrics = {m.label: m.value for m in at.metric}
    assert metrics == {
        "Nodule size": "18 x 15 mm",
        "Lung-RADS": "4B",
        "SUVmax": "4.2",
        "FEV1": "62%",
        "DLCO": "58%",
        "Coagulation": "Normal",
    }
    assert [t.label for t in at.tabs] == ["Summary", "Evidence", "Run details", "JSON"]
    assert any("right upper lobe" in m.value for m in at.markdown)
    assert at.get("download_button")  # JSON download offered
    assert all(not b.disabled for b in at.button if b.label in ("Use sample case",))  # re-enabled after the run
    status = at.get("status")[0]
    assert status.proto.label.startswith("APPROVE - completed in")
    assert status.proto.state == 2 and not status.proto.expanded  # complete and collapsed
    log = " ".join(m.value for m in at.markdown)
    assert "Extracting 1/5: 01_Prior_Auth_Request_Form.pdf (rules)" in log
    assert "Done" in log
    assert len(at.dataframe) == 1  # evidence table
    assert len(at.table) == 1  # clinical summary


def test_llm_mode_without_key_shows_error_not_crash():
    at = _app()
    at.sidebar.selectbox[0].select("llm")
    at = _click(at.run(), "Use sample case")
    assert not at.exception
    assert any("ANTHROPIC_API_KEY" in e.value for e in at.error)
    assert not next(b for b in at.button if b.label == "Use sample case").disabled
    assert not at.metric  # no result area after an error
    assert not at.success


def test_upload_path_reviews_uploaded_pdfs_and_rejects_non_pdf():
    import importlib.util
    import sys

    import pytest

    from pa_review.errors import IngestionError

    spec = importlib.util.spec_from_file_location("streamlit_app", APP)
    module = importlib.util.module_from_spec(spec)
    sys.modules["streamlit_app"] = module
    spec.loader.exec_module(module)  # no UI is rendered on import

    class Upload:
        def __init__(self, path: Path) -> None:
            self.name = path.name
            self._data = path.read_bytes()

        def getvalue(self) -> bytes:
            return self._data

    case = Path(APP).parents[1] / "data" / "case_PA-2025-847291"
    result = module._run_uploads([Upload(p) for p in sorted(case.glob("*.pdf"))], "rules")
    assert result["recommendation"]["status"] == "APPROVE"
    assert len(result["audit"]["documents"]) == 5

    bogus = type("U", (), {"name": "x.pdf", "getvalue": lambda self: b"not a pdf"})()
    with pytest.raises(IngestionError):
        module._run_uploads([bogus], "rules")


def test_manual_review_shows_amber_banner_and_red_badge(monkeypatch):
    """A material flag (MRN mismatch) must render the amber banner and a red badge."""
    import pa_review.pipeline as pipeline_module
    from pa_review.extraction.rules import RulesExtractor

    class MrnTamperingExtractor(RulesExtractor):
        def extract(self, doc):
            result = super().extract(doc)
            return result.model_copy(update={"mrn": "000000"}) if doc.doc_type == "lab_results" else result

    monkeypatch.setattr(pipeline_module, "RulesExtractor", MrnTamperingExtractor)
    at = _click(_app(), "Use sample case")
    assert not at.exception
    assert [w.value for w in at.warning] == ["## ⚠️ MANUAL REVIEW"]
    assert not at.success
    assert any(":red-badge[MATERIAL] `PATIENT_IDENTITY_MISMATCH`" in m.value for m in at.markdown)


def test_theme_file_uses_the_medical_palette():
    config = (Path(APP).parents[1] / ".streamlit" / "config.toml").read_text()
    assert 'primaryColor = "#0F6E8C"' in config
    assert 'base = "light"' in config
