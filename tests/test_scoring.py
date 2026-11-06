"""Tests for ATS scoring, quality checks and recommendations."""

from __future__ import annotations

import pytest

from src.config import ScoreBands, ScoringWeights
from src.nlp.extractor import JobSkill, SkillAnalysis
from src.nlp.profile_extractor import EducationResult, ExperienceResult
from src.nlp.similarity import SimilarityResult
from src.scoring.ats_score import ATSScorer
from src.scoring.quality import assess_resume_quality
from src.scoring.recommendation import Priority, RecommendationEngine


def _skills(matched: list[str], missing: list[str], preferred: tuple[str, ...] = ()) -> SkillAnalysis:
    """Build a SkillAnalysis by hand."""
    job = {n: JobSkill(n, "DevOps" if n in {"Docker", "Kubernetes"} else "Programming Languages",
                       n not in preferred, 0.5 if n in preferred else 1.0)
           for n in matched + missing}
    cats = {n: js.category for n, js in job.items()}
    return SkillAnalysis(matched, missing, [], job, {n: 1 for n in matched}, cats)


def test_weights_must_sum_to_one() -> None:
    """Invalid weights are rejected at construction time."""
    with pytest.raises(ValueError):
        ScoringWeights(similarity=0.5, skills=0.5, education=0.5, experience=0.0)


def test_overall_is_weighted_sum() -> None:
    """Overall = 45% similarity + 30% skills + 15% education + 10% experience."""
    result = ATSScorer().score(
        SimilarityResult(0.6), _skills(["Python"], ["SQL"]),
        EducationResult(score=1.0), ExperienceResult(score=0.5))
    expected = (0.45 * 0.6 + 0.30 * 0.5 + 0.15 * 1.0 + 0.10 * 0.5) * 100
    assert result.overall == pytest.approx(expected, abs=0.05)
    assert sum(c.contribution for c in result.components) == pytest.approx(result.overall, abs=0.1)
    assert {c.key for c in result.components} == {"similarity", "skills", "education", "experience"}
    assert result.component("similarity").explanation and result.component("skills").explanation


def test_score_responds_to_evidence() -> None:
    """Better evidence always produces a higher score (no hardcoding)."""
    scorer = ATSScorer()
    low = scorer.score(SimilarityResult(0.1), _skills([], ["Python"]), EducationResult(score=0),
                       ExperienceResult(score=0))
    high = scorer.score(SimilarityResult(0.9), _skills(["Python"], []), EducationResult(score=1),
                        ExperienceResult(score=1))
    assert low.overall < high.overall
    assert low.overall == pytest.approx(4.5)
    assert high.overall == pytest.approx(95.5)


def test_score_bands() -> None:
    """Bands label scores by threshold."""
    bands = ScoreBands()
    assert bands.label(85) == "Excellent match"
    assert bands.label(70) == "Good match"
    assert bands.label(55) == "Fair match"
    assert bands.label(10) == "Needs improvement"


def test_quality_signals() -> None:
    """Quality checks detect metrics, verbs, sections and contact details."""
    text = ("Jane Doe\njane@x.com | +1 415 555 0101 | linkedin.com/in/jane\n"
            "EXPERIENCE\n- Reduced latency by 40% across 3 services\n- Led migration of 12 apps\n"
            "SKILLS\nPython")
    q = assess_resume_quality(text)
    assert q.has_email and q.has_phone and q.has_linkedin and not q.has_github
    assert q.quantified_lines == 2
    assert {"reduced", "led"} <= set(q.action_verbs_used)
    assert "summary" in q.missing_sections and "experience" not in q.missing_sections


def test_recommendations_are_explainable_and_prioritised() -> None:
    """Missing required skills produce HIGH-priority recs with a trigger."""
    skills = _skills(["Python"], ["Docker", "Kubernetes"], preferred=("Kubernetes",))
    report = RecommendationEngine().generate(
        skills, SimilarityResult(0.5), EducationResult(), ExperienceResult(),
        assess_resume_quality("Python developer"))
    devops = [r for r in report.recommendations if r.area == "Skills"]
    assert len(devops) == 1
    assert devops[0].priority is Priority.HIGH
    assert "Docker" in devops[0].title and "required: Docker" in devops[0].trigger
    assert "preferred: Kubernetes" in devops[0].trigger
    priorities = [r.priority for r in report.recommendations]
    assert priorities == sorted(priorities)
    assert any(r.title == "Include quantified project outcomes" for r in report.recommendations)
    assert all(r.trigger for r in report.recommendations)


def test_experience_gap_recommendation() -> None:
    """A large experience gap is flagged as HIGH priority."""
    report = RecommendationEngine().generate(
        _skills([], []), SimilarityResult(0.5), EducationResult(),
        ExperienceResult(required_years=5, resume_years=1, date_ranges=["2023 - Present"]),
        assess_resume_quality("x"))
    gap = next(r for r in report.recommendations if r.title == "Surface all relevant experience")
    assert gap.priority is Priority.HIGH
