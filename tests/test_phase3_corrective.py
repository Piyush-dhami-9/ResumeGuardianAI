"""Regression tests for the Phase 3 review defects D1–D3.

Written before the corrective patch; each failed against the Phase 3 working
tree (see the patch report for the before/after run).
"""

from __future__ import annotations

from datetime import date

import pytest

from src.nlp.profile_extractor import EducationExtractor, ExperienceExtractor

TODAY = date(2026, 11, 6)


@pytest.fixture()
def experience() -> ExperienceExtractor:
    """Experience extractor with a fixed reference date."""
    return ExperienceExtractor(today=TODAY)


@pytest.fixture()
def education() -> EducationExtractor:
    """Education extractor with a fixed reference date."""
    return EducationExtractor(today=TODAY)


def _months(extractor: ExperienceExtractor, text: str) -> int:
    """Documented months for a resume text."""
    return extractor.analyze(text, "").timeline_months


# =========================================================================== #
# D1: ISO-style year-month dates must not be read as "2022-23" year ranges
# =========================================================================== #
@pytest.mark.parametrize(("line", "months"), [
    # The three failing examples from the review
    ("Dev | 2021-05", 0),
    ("Dev | 2019/03 - 2021/06", 28),
    ("Graduated 2021-05", 0),
    # Year-month ranges in ISO (dash) form use the inclusive-month policy too
    ("Dev | 2019-03 - 2021-06", 28),
    ("Dev | 2022-12 - Present", 48),
    # A single year-month date is not a range
    ("Dev | 2024/01", 0),
    ("Updated 2024-01-15", 0),
])
def test_iso_year_month_dates(experience: ExperienceExtractor, line: str, months: int) -> None:
    """Year-month dates are parsed as dates, never as two-digit year ranges."""
    assert _months(experience, f"EXPERIENCE\n{line}") == months


@pytest.mark.parametrize(("line", "months"), [
    ("Dev | 2022-23", 12),       # Jul 2022 – Jun 2023 (year-only → mid-year)
    ("Dev | 2012-13", 12),
    ("Dev | FY2020–21", 12),     # en dash; "21" cannot be a month → year range
])
def test_short_year_ranges_preserved(experience: ExperienceExtractor, line: str, months: int) -> None:
    """Legitimate 'YYYY-YY' ranges keep working."""
    assert _months(experience, f"EXPERIENCE\n{line}") == months


@pytest.mark.parametrize("line", [
    "Dev | 2010-11",   # Nov 2010 or 2010–2011? Ambiguous → conservative: no experience
    "Dev | 2011-12",
    "Dev | 2021/22",   # slash is a year-month separator, never a short year range
])
def test_ambiguous_short_forms_are_conservative(experience: ExperienceExtractor, line: str) -> None:
    """A two-digit end that could be a month (01–12) or uses '/' is not a range."""
    assert _months(experience, f"EXPERIENCE\n{line}") == 0


@pytest.mark.parametrize("line", [
    "Dev | 2019/13 - 2021/06",   # month 13
    "Dev | 13/2020 - 06/2021",   # month 13 (month-first form)
    "Dev | 2019-00 - 2021-06",   # month 00
])
def test_invalid_month_values_rejected(experience: ExperienceExtractor, line: str) -> None:
    """A range with an impossible month is rejected rather than guessed."""
    assert _months(experience, f"EXPERIENCE\n{line}") == 0


@pytest.mark.parametrize(("line", "months"), [
    ("Dev | 2027-28", 0),          # entirely in the future
    ("Dev | 2025-27", 17),         # Jul 2025 – capped at Nov 2026
    ("Dev | 2026-05 - 2027-08", 7),  # May 2026 – capped at Nov 2026
])
def test_future_years_do_not_inflate(experience: ExperienceExtractor, line: str, months: int) -> None:
    """Future endpoints are ignored or capped at the current month."""
    assert _months(experience, f"EXPERIENCE\n{line}") == months


@pytest.mark.parametrize(("line", "months"), [
    ("Dev | Jan 2019 - Jun 2021", 30),
    ("Dev | 03/2019 - 06/2021", 28),
    ("Dev | 01.2020 - 06.2021", 18),
    ("Dev | Jan '20 - Mar '22", 27),
    ("Dev | Sept 2020 - Present", 75),
    ("Dev | 2019 - 2021", 24),
])
def test_existing_formats_unchanged(experience: ExperienceExtractor, line: str, months: int) -> None:
    """Formats supported before the patch still produce the same durations."""
    assert _months(experience, f"EXPERIENCE\n{line}") == months


# =========================================================================== #
# D2: a degree's status comes from its own dates, not neighbouring lines
# =========================================================================== #
@pytest.mark.parametrize("resume", [
    "EDUCATION\nB.Tech, 2017 - 2021\nCurrent GPA: 8.6",
    "EDUCATION\nB.Tech, 2017 - 2021\nTeaching Assistant (2023 - Present)",
    "EDUCATION\nB.Tech in Computer Science\nCurrent GPA: 8.6",
    "EDUCATION\nB.Tech in Computer Science",                        # completed, no dates
    "EDUCATION\nB.Tech in Computer Science\nXYZ University, 2017 - 2021",
])
def test_completed_degree_stays_completed(education: EducationExtractor, resume: str) -> None:
    """Unrelated 'current'/'present' text near a degree does not make it in progress."""
    result = education.analyze(resume, "Bachelor's degree required")
    assert result.highest_level == "Bachelor", result.explanation
    assert result.pursuing_degrees == []


@pytest.mark.parametrize("resume", [
    "EDUCATION\nB.Tech, 2023–Present",
    "EDUCATION\nB.Tech, 2023 - Present",
    "EDUCATION\nB.Tech (Expected 2027)",
    "EDUCATION\nPursuing B.Tech in CSE",
    "EDUCATION\nCurrently enrolled in B.Tech",
    "EDUCATION\nB.Tech in Computer Science\nXYZ University, 2023 - Present",
    "EDUCATION\nB.Tech in Computer Science\nExpected 2027",
])
def test_in_progress_degree_markers(education: EducationExtractor, resume: str) -> None:
    """Explicit markers and degree-owned 'Present' ranges still mean in progress."""
    result = education.analyze(resume, "Bachelor's degree required")
    assert result.highest_level is None, result.explanation
    assert result.pursuing_degrees == ["Bachelor"]


def test_multiple_degrees_with_different_statuses(education: EducationExtractor) -> None:
    """Each degree gets its own status."""
    resume = ("EDUCATION\nPh.D. in Machine Learning, 2024 - Present\n"
              "M.S. in Computer Science, 2021 - 2023\nCurrent GPA: 3.9\n"
              "B.S. in Computer Science, 2016 - 2020")
    result = education.analyze(resume, "Master's degree required")
    assert result.highest_level == "Master"
    assert result.resume_degrees == ["Master", "Bachelor"]
    assert result.pursuing_degrees == ["Doctorate"]


def test_employment_section_does_not_affect_degree(education: EducationExtractor) -> None:
    """Dates in other sections never change a degree's status."""
    resume = ("EXPERIENCE\nTeaching Assistant | 2023 - Present\n"
              "EDUCATION\nB.Tech in Computer Science, 2017 - 2021")
    result = education.analyze(resume, "Bachelor's degree required")
    assert result.highest_level == "Bachelor"
    assert result.pursuing_degrees == []


# =========================================================================== #
# D3: "since" and lone seasons count only inside a recognised Experience section
# =========================================================================== #
def test_since_in_summary_not_counted(experience: ExperienceExtractor) -> None:
    """'Coding since 2010' in a summary is not employment."""
    resume = "Summary:\nCoding since 2010.\n\nWORK:\nDeveloper at Company (2022 - 2024)"
    result = experience.analyze(resume, "")
    assert result.timeline_months == 24  # Jul 2022 – Jun 2024 only
    assert result.date_ranges == ["2022 - 2024"]


def test_season_in_education_not_counted(experience: ExperienceExtractor) -> None:
    """An academic honour with a season is not employment."""
    resume = ("EXPERIENCE\nDeveloper | Jan 2023 - Dec 2023\n"
              "EDUCATION\nB.Tech in Computer Science, 2017 - 2021\nDean's list, Fall 2019")
    assert _months(experience, resume) == 12


@pytest.mark.parametrize(("line", "months"), [
    ("Dev | Since 2020", 77),
    ("Intern | Summer 2022", 3),
    ("Dev | Fall 2021 – Spring 2022", 9),
])
def test_open_forms_inside_experience_section(experience: ExperienceExtractor, line: str,
                                              months: int) -> None:
    """Inside a recognised Experience section the open forms still count."""
    assert _months(experience, f"EXPERIENCE\n{line}") == months


def test_no_experience_heading(experience: ExperienceExtractor) -> None:
    """Without an Experience heading, only explicit start–end ranges count."""
    resume = ("Jane Doe\nCoding since 2010.\nDean's list, Fall 2019\n"
              "Developer at Acme, Jan 2020 - Dec 2021")
    result = experience.analyze(resume, "")
    assert result.timeline_months == 24
    assert result.date_ranges == ["Jan 2020 - Dec 2021"]


def test_work_heading_is_an_experience_section(experience: ExperienceExtractor) -> None:
    """'WORK' is recognised as an Experience heading and ends at the next heading."""
    resume = ("WORK\nIntern | Summer 2022\nDeveloper | Since Jan 2024\n"
              "EDUCATION\nB.Tech, 2017 - 2021\nDean's list, Fall 2019")
    result = experience.analyze(resume, "")
    # Summer 2022 (3) + Jan 2024 – Nov 2026 (35); education dates excluded.
    assert result.timeline_months == 38
    assert sorted(result.date_ranges) == ["Since Jan 2024", "Summer 2022"]
