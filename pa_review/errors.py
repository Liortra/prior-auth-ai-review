"""Specific exceptions raised by the pipeline stages."""


class PAReviewError(Exception):
    """Base class for all errors raised by this package."""


class IngestionError(PAReviewError):
    """Input files are missing, unreadable or not PDFs."""


class ExtractionError(PAReviewError):
    """An extractor could not produce a valid DocExtraction."""


class LLMError(PAReviewError):
    """The LLM call failed or returned unusable output."""
