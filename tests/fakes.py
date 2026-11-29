"""Test doubles. No test may call the network."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pa_review.models import DocExtraction, Document

ToolHandler = Callable[[str], dict[str, Any]]


class FakeLLMClient:
    """Returns canned output; an Exception instance (or a handler raising) simulates failures."""

    model = "fake-model"

    def __init__(
        self,
        tool: dict[str, Any] | ToolHandler | Exception | None = None,
        text: str | Exception = "Fake explanation.",
    ) -> None:
        self._tool = tool
        self._text = text
        self.tool_calls: list[dict[str, Any]] = []
        self.complete_calls: list[dict[str, str]] = []

    def call_tool(self, system: str, user: str, tool_name: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.tool_calls.append({"system": system, "user": user, "tool_name": tool_name, "schema": schema})
        tool = self._tool
        if isinstance(tool, Exception):
            raise tool
        if callable(tool):
            return tool(user)
        assert tool is not None, "no canned tool output configured"
        return tool

    def complete(self, system: str, user: str) -> str:
        self.complete_calls.append({"system": system, "user": user})
        if isinstance(self._text, Exception):
            raise self._text
        return self._text


def canned_from_rules(documents: list[Document], override: Callable[[Document, dict], dict] | None = None):
    """Tool handler that answers each document with the (grounded) rules extraction of it."""
    from pa_review.extraction.rules import RulesExtractor

    def handler(user: str) -> dict[str, Any]:
        doc = next(d for d in documents if d.text in user)
        data = RulesExtractor().extract(doc).model_dump(mode="json")
        return override(doc, data) if override else data

    return handler


def with_value(extraction: DocExtraction, **update: Any) -> dict[str, Any]:
    return extraction.model_copy(update=update).model_dump(mode="json")
