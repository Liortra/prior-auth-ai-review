"""Thin adapter over the Anthropic SDK (ADR-009: swap provider/deployment here only).

Everything else depends on the ``LLMClient`` Protocol, so tests use a fake and
production can point at a compliant deployment without touching callers.
"""

from __future__ import annotations

from typing import Any, Protocol

import anthropic

from pa_review.config import Settings
from pa_review.errors import LLMError

_MAX_RETRIES = 2


class LLMClient(Protocol):
    """What the pipeline needs from an LLM: forced structured output and short text."""

    model: str

    def call_tool(self, system: str, user: str, tool_name: str, schema: dict[str, Any]) -> dict[str, Any]: ...

    def complete(self, system: str, user: str) -> str: ...


class AnthropicClient:
    """Claude via the Anthropic SDK: timeout, retries, errors as ``LLMError``.

    No sampling parameters are sent: current SDK/models reject ``temperature``. Reproducibility of the
    decision comes from validation, grounding and deterministic rules, not from sampling (ADR-018).
    """

    def __init__(self, settings: Settings, sdk: anthropic.Anthropic | None = None) -> None:
        self.model = settings.model
        self._max_tokens = settings.max_tokens
        self._sdk = sdk or anthropic.Anthropic(
            api_key=settings.anthropic_api_key, timeout=settings.llm_timeout_s, max_retries=_MAX_RETRIES
        )

    def call_tool(self, system: str, user: str, tool_name: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Ask for a call of ``tool_name`` (prompted, not forced) and return its JSON input; the caller validates it."""
        response = self._create(
            system,
            user,
            tools=[{"name": tool_name, "description": "Record the extracted facts.", "input_schema": schema}],
            tool_choice={"type": "auto"},  # forced tool_choice is rejected by current models (ADR-018)
        )
        for block in response.content:
            if block.type == "tool_use" and block.name == tool_name and isinstance(block.input, dict):
                return block.input
        raise LLMError("The model did not return the requested tool call")

    def complete(self, system: str, user: str) -> str:
        """Plain text completion."""
        response = self._create(system, user)
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        if not text:
            raise LLMError("The model returned no text")
        return text

    def _create(self, system: str, user: str, **extra: Any) -> Any:
        try:
            response = self._sdk.messages.create(
                model=self.model,
                max_tokens=self._max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                **extra,
            )
        except anthropic.APIError as exc:
            # Only the exception type: messages may echo request content (PHI).
            raise LLMError(f"Anthropic request failed: {type(exc).__name__}") from exc
        if response.stop_reason == "max_tokens":
            raise LLMError("The model output was truncated (max_tokens)")
        return response
