"""Pure helpers that turn raw document strings into canonical values."""

from __future__ import annotations

import re
from datetime import date, datetime

_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%B %d, %Y", "%b %d, %Y", "%b. %d, %Y")

LOBE_ABBREVIATIONS: dict[str, str] = {
    "RUL": "right upper lobe",
    "RML": "right middle lobe",
    "RLL": "right lower lobe",
    "LUL": "left upper lobe",
    "LLL": "left lower lobe",
}

_LOBE_RE = re.compile(
    r"\b(?P<full>(?:right|left)\s+(?:upper|middle|lower)\s+lobe)\b|\b(?P<abbr>RUL|RML|RLL|LUL|LLL)\b|\b(?P<ling>lingula)\b",
    re.IGNORECASE,
)


def to_iso_date(text: str) -> str | None:
    """Convert 'MM/DD/YYYY' or 'Month D, YYYY' to ISO 'YYYY-MM-DD'; ``None`` if unparseable."""
    cleaned = re.sub(r"\s+", " ", text.strip())
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def format_name(raw: str) -> str:
    """'JOHNSON, MARGARET A.' -> 'Margaret A. Johnson'. Names without a comma are only re-cased."""
    if "," in raw:
        last, _, first = raw.partition(",")
        raw = f"{first.strip()} {last.strip()}"
    return " ".join(_title_token(tok) for tok in raw.split())


def _title_token(token: str) -> str:
    return "-".join(part.capitalize() for part in token.split("-"))


def lobe_of(text: str) -> str | None:
    """First lung lobe mentioned, as a lower-case full name ('RUL' -> 'right upper lobe')."""
    m = _LOBE_RE.search(text)
    if not m:
        return None
    if m.group("full"):
        return re.sub(r"\s+", " ", m.group("full").lower())
    if m.group("abbr"):
        return LOBE_ABBREVIATIONS[m.group("abbr").upper()]
    return "lingula"


def age_on(dob: str, on: str) -> int:
    """Age in whole years on date ``on``; both arguments are ISO dates."""
    born = date.fromisoformat(dob)
    ref = date.fromisoformat(on)
    return ref.year - born.year - ((ref.month, ref.day) < (born.month, born.day))
