from pathlib import Path

import pytest

from pa_review.ingestion import load_folder
from pa_review.models import Document

CASE_DIR = Path(__file__).resolve().parent.parent / "data" / "case_PA-2025-847291"
SAMPLE_FILES = (
    "01_Prior_Auth_Request_Form.pdf",
    "02_Clinical_Notes_H_and_P.pdf",
    "03_CT_Chest_Report.pdf",
    "04_Laboratory_Results.pdf",
    "05_Pulmonary_Function_Tests.pdf",
)
SKIP_MESSAGE = "Sample PDFs not found – copy them into data/case_PA-2025-847291/"


@pytest.fixture(autouse=True)
def _offline_by_default(monkeypatch):
    """Tests never use a real API key: an empty value also stops load_dotenv() from filling it in."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")


@pytest.fixture(scope="session")
def case_dir() -> Path:
    """Folder with the five sample PDFs; tests that need the real documents skip when they are absent."""
    if not all((CASE_DIR / name).is_file() for name in SAMPLE_FILES):
        pytest.skip(SKIP_MESSAGE)
    return CASE_DIR


@pytest.fixture(scope="session")
def case_docs(case_dir: Path) -> list[Document]:
    """The five sample documents, loaded once."""
    return load_folder(case_dir)
