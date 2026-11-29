"""Settings and clinical thresholds (single source of truth).

Thresholds are policy, not logic: a clinician should be able to review and
change them here without touching the rules (ADR-008). Values are defaults for
the exercise, not clinical guidance.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

DEFAULT_MODEL = "claude-sonnet-5-5"


@dataclass(frozen=True)
class Settings:
    """Runtime configuration. An empty API key selects offline (rules) mode."""

    anthropic_api_key: str = field(default="", repr=False)  # never shown in logs/tracebacks
    model: str = DEFAULT_MODEL
    max_tokens: int = 4096
    llm_timeout_s: float = 60.0

    @property
    def llm_enabled(self) -> bool:
        """True when an API key is configured."""
        return bool(self.anthropic_api_key)

    @classmethod
    def from_env(cls) -> Settings:
        """Load settings from the environment, reading a local ``.env`` if present."""
        load_dotenv()
        return cls(
            anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", "").strip(),
            model=os.environ.get("PA_MODEL", "").strip() or DEFAULT_MODEL,
            max_tokens=int(os.environ.get("PA_MAX_TOKENS", "4096")),
            llm_timeout_s=float(os.environ.get("PA_LLM_TIMEOUT_S", "60")),
        )


@dataclass(frozen=True)
class Thresholds:
    """Clinical and coding thresholds used by criteria and consistency checks."""

    SUSPICIOUS_LUNG_RADS: frozenset[str] = frozenset({"4A", "4B", "4X"})
    HIGH_RISK_MALIGNANCY_PERCENT: float = 65.0
    MAX_INR: float = 1.5
    MIN_PLATELETS_K: float = 50.0
    MAX_PTT_SECONDS: float = 40.0
    MIN_FEV1_PERCENT: float = 40.0
    NODULE_SIZE_TOLERANCE_MM: float = 2.0
    PFT_TOLERANCE_POINTS: float = 2.0
    BIOPSY_CPT: frozenset[str] = frozenset({"31628", "31629"})
    NODULE_ICD: frozenset[str] = frozenset({"R91.1", "R91.8"})
    NAVIGATION_CPT: str = "31627"
    ADDITIONAL_LOBE_CPT: str = "31632"


THRESHOLDS = Thresholds()
