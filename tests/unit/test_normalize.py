import pytest

from pa_review.normalize import age_on, format_name, lobe_of, to_iso_date


@pytest.mark.parametrize(
    ("raw", "iso"),
    [
        ("03/15/1952", "1952-03-15"),
        ("3/5/2025", "2025-03-05"),
        ("December 10, 2025", "2025-12-10"),
        ("Dec 10, 2025", "2025-12-10"),
        ("2025-12-10", "2025-12-10"),
        ("not a date", None),
        ("13/45/2025", None),
    ],
)
def test_to_iso_date(raw, iso):
    assert to_iso_date(raw) == iso


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("JOHNSON, MARGARET A.", "Margaret A. Johnson"),
        ("SMITH-JONES, ANNA", "Anna Smith-Jones"),
        ("margaret a. johnson", "Margaret A. Johnson"),
    ],
)
def test_format_name(raw, expected):
    assert format_name(raw) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("nodule in the right upper lobe, posterior segment", "right upper lobe"),
        ("Right  Upper\nLobe lesion", "right upper lobe"),
        ("RUL nodule", "right upper lobe"),
        ("LLL ground-glass", "left lower lobe"),
        ("RML", "right middle lobe"),
        ("in the lingula", "lingula"),
        ("4mm nodule in the left lower lobe; also RUL", "left lower lobe"),
        ("no lobe here", None),
        ("", None),
    ],
)
def test_lobe_of(text, expected):
    assert lobe_of(text) == expected


@pytest.mark.parametrize(
    ("dob", "on", "age"),
    [
        ("1952-03-15", "2025-11-10", 73),
        ("1952-03-15", "2025-03-14", 72),
        ("1952-03-15", "2025-03-15", 73),
    ],
)
def test_age_on(dob, on, age):
    assert age_on(dob, on) == age
