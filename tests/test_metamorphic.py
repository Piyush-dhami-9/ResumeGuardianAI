"""Metamorphic robustness tests (Phase 5.4).

Every test states a transformation and the behaviour expected afterwards; the
tolerances live in ``scripts/evaluation/metamorphic.py`` and were fixed before
results were measured.

* A plain test is an invariant that holds today. If it fails, that is a
  **regression**.
* ``xfail(strict=True)`` marks a **known weakness** documented in the Phase 5
  audit. Strict means that if the weakness is ever fixed, the test reports
  XPASS as a failure so the marker is removed deliberately, not forgotten.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.evaluation import metamorphic as mm  # noqa: E402

SAMPLES = list(mm.SAMPLE_PAIRS)

STUFFING = pytest.mark.xfail(strict=True, reason=(
    "Known weakness (Phase 5 audit §4, similarity): TF-IDF rewards text copied from the job "
    "description; measured +20 to +25 ATS points."))
ALIAS_SIMILARITY = pytest.mark.xfail(strict=True, reason=(
    "Known weakness (Phase 5 audit §4, TF-IDF synonyms): skills still match, but similarity "
    "treats aliases as different words; measured −4.7 (web) and −2.1 (ML) ATS points."))
DEGREE_PLACEMENT = pytest.mark.xfail(strict=True, reason=(
    "Known weakness (Phase 5 audit §4, parsing/order): when an Education section exists, a "
    "degree stated elsewhere is ignored; measured education 1.0 → 0.0, −15.2 ATS points."))


def _explain(outcome: mm.Outcome) -> str:
    return (f"{outcome.check}/{outcome.sample}: {outcome.transformation}. Expected: {outcome.invariant}. "
            f"Baseline {outcome.baseline.summary()} → transformed {outcome.transformed.summary()}")


# --------------------------------------------------------------------------- #
# 1 & 8. Line, section and placement reordering
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("sample", SAMPLES)
def test_bullet_reordering_is_invariant(sample: str) -> None:
    """Reversing bullets within each role/section changes nothing."""
    outcome = mm.check_equivalence(sample, "bullet_reorder", mm.reverse_bullets_within_sections,
                                   "Reverse bullet order within each role/section")
    assert outcome.holds, _explain(outcome)


@pytest.mark.parametrize("sample", SAMPLES)
def test_section_reordering_is_invariant(sample: str) -> None:
    """Reversing the section order (headings kept) changes nothing."""
    outcome = mm.check_equivalence(sample, "section_reorder", mm.reverse_section_order,
                                   "Reverse the order of sections")
    assert outcome.holds, _explain(outcome)


@pytest.mark.parametrize("sample", SAMPLES)
def test_education_section_placement_is_invariant(sample: str) -> None:
    """Moving EDUCATION before EXPERIENCE changes nothing."""
    outcome = mm.check_equivalence(sample, "education_first", lambda t: mm.move_section_first(t, "EDUCATION"),
                                   "Move EDUCATION first")
    assert outcome.holds, _explain(outcome)


@DEGREE_PLACEMENT
def test_degree_outside_education_section_is_recognised() -> None:
    """A degree written in the Summary should still count."""
    outcome = mm.check_degree_outside_education()
    assert outcome.holds, _explain(outcome)


def test_dated_role_under_projects_is_not_employment() -> None:
    """Acceptable behaviour: dates in PROJECTS never add experience."""
    outcome = mm.check_role_in_projects()
    assert outcome.holds, _explain(outcome)


# --------------------------------------------------------------------------- #
# 2. Duplicate content
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("sample", SAMPLES)
def test_duplicate_content_is_invariant(sample: str) -> None:
    """Repeating the whole resume adds no score (no double-counted experience)."""
    outcome = mm.check_equivalence(sample, "duplicate", mm.duplicate, "Resume content duplicated")
    assert outcome.holds, _explain(outcome)


# --------------------------------------------------------------------------- #
# 3. Keyword stuffing
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("sample", [pytest.param(s, marks=STUFFING) for s in SAMPLES])
def test_job_description_stuffing_does_not_raise_score(sample: str) -> None:
    """Copying the job text into a resume must not raise the score materially."""
    outcome = mm.check_stuffing(sample)
    assert outcome.holds, _explain(outcome)


# --------------------------------------------------------------------------- #
# 4. Unrelated filler
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("sample", SAMPLES)
def test_unrelated_filler_is_tolerated(sample: str) -> None:
    """~150 unrelated words add no skills and cost at most a few points."""
    outcome = mm.check_filler(sample)
    assert outcome.holds, _explain(outcome)


# --------------------------------------------------------------------------- #
# 5. Synonym / alias substitution
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("sample", SAMPLES)
def test_aliases_are_the_same_skills(sample: str) -> None:
    """Database aliases (sklearn, postgres, k8s, ...) keep the same skill matches."""
    outcome = mm.check_alias_skills(sample)
    assert outcome.holds, _explain(outcome)


@pytest.mark.parametrize("sample", [
    "data_scientist",
    pytest.param("web_developer", marks=ALIAS_SIMILARITY),
    pytest.param("ml_engineer", marks=ALIAS_SIMILARITY),
])
def test_aliases_barely_change_score(sample: str) -> None:
    """Aliases should move the overall score by at most a couple of points."""
    outcome = mm.check_alias_score(sample)
    assert outcome.holds, _explain(outcome)


# --------------------------------------------------------------------------- #
# 6. Required-skill addition (monotonicity)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("sample", SAMPLES)
def test_adding_required_skill_never_lowers_score(sample: str) -> None:
    """Adding a missing required skill raises coverage and never lowers the score."""
    outcome = mm.check_required_skill_addition(sample)
    assert outcome.holds, _explain(outcome)


@pytest.mark.parametrize("sample", SAMPLES)
def test_adding_unrequested_skill_is_harmless(sample: str) -> None:
    """A skill the job does not ask for leaves coverage alone and costs ≤ 1 point."""
    outcome = mm.check_extra_skill_addition(sample)
    assert outcome.holds, _explain(outcome)


# --------------------------------------------------------------------------- #
# 7. Formatting-only changes
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("variant", list(mm.FORMATTING_VARIANTS))
@pytest.mark.parametrize("sample", SAMPLES)
def test_formatting_only_changes_are_invariant(sample: str, variant: str) -> None:
    """Bullets, whitespace, line endings and heading case do not matter."""
    outcome = mm.check_formatting(sample, variant)
    assert outcome.holds, _explain(outcome)


@pytest.mark.parametrize("sample", SAMPLES)
def test_docx_and_text_are_equivalent(sample: str) -> None:
    """The same text as DOCX scores the same as plain text."""
    outcome = mm.check_equivalence(sample, "docx_round_trip", mm.docx_round_trip, "DOCX round trip")
    assert outcome.holds, _explain(outcome)


# --------------------------------------------------------------------------- #
# Transformation sanity: each transformation really changes the input
# --------------------------------------------------------------------------- #
def test_transformations_change_the_text() -> None:
    """Guard against a no-op transformation making an invariant pass trivially."""
    resume, job = mm.sample_texts("data_scientist")
    transformed = {
        "bullets": mm.reverse_bullets_within_sections(resume), "sections": mm.reverse_section_order(resume),
        "education_first": mm.move_section_first(resume, "EDUCATION"), "duplicate": mm.duplicate(resume),
        "stuffing": mm.stuff_job_description(resume, job), "filler": mm.add_filler(resume),
        "aliases": mm.substitute(resume, mm.ALIASES["data_scientist"]),
        "degree": mm.move_degree_to_summary(resume), "projects": mm.move_first_role_to_projects(resume),
        **{name: fn(resume) for name, fn in mm.FORMATTING_VARIANTS.items()},
    }
    unchanged = [name for name, text in transformed.items() if text == resume]
    assert unchanged == []
    assert sorted(resume.split()) == sorted(transformed["bullets"].split())
    assert sorted(resume.split()) == sorted(transformed["sections"].split())
    assert all(alias in transformed["aliases"] for alias in mm.ALIASES["data_scientist"].values())
