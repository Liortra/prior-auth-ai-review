"""Extractor protocol: the seam between document text and structured facts."""

from __future__ import annotations

from typing import Protocol

from pa_review.models import DocExtraction, Document


class Extractor(Protocol):
    """Turns ONE document into the facts it states (never infers missing values)."""

    name: str

    def extract(self, doc: Document) -> DocExtraction: ...
