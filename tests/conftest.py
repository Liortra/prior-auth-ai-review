import pytest


@pytest.fixture(autouse=True)
def _offline_by_default(monkeypatch):
    """Tests never use a real API key: an empty value also stops load_dotenv() from filling it in."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
