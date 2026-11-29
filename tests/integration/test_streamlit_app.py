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


def test_sample_case_renders_approve_and_details():
    at = _click(_app(), "Use sample case")
    assert not at.exception
    assert [s.value for s in at.success] == ["APPROVE"]
    text = " ".join(m.value for m in at.markdown)
    assert "✅ **SUSPICIOUS_NODULE**" in text
    assert "`PET_REPORT_MISSING`" in text
    assert "Minor (reported to the reviewer)" in text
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
