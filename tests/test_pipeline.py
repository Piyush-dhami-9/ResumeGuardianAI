"""End-to-end tests on the bundled sample data."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.pipeline import ResumeAnalyzer
from src.utils.report import build_json_report, build_markdown_report


@pytest.mark.parametrize(("resume", "job"), [
    ("resume_data_scientist.txt", "job_data_scientist.txt"),
    ("resume_web_developer.docx", "job_full_stack.docx"),
    ("resume_ml_engineer.pdf", "job_ml_engineer.pdf"),
])
def test_matching_pairs_beat_mismatched_pairs(analyzer: ResumeAnalyzer, resume_dir: Path,
                                              job_dir: Path, resume: str, job: str) -> None:
    """A resume scores higher against its own job than against an unrelated one."""
    matched = analyzer.analyze_files(resume_dir / resume, job_dir / job)
    others = [j.name for j in job_dir.iterdir() if j.name != job and not j.name.startswith(".")]
    for other in others:
        mismatched = analyzer.analyze_files(resume_dir / resume, job_dir / other)
        assert matched.ats.overall > mismatched.ats.overall, other
        assert matched.similarity.score > mismatched.similarity.score, other


def test_full_analysis_output(analyzer: ResumeAnalyzer, resume_dir: Path, job_dir: Path) -> None:
    """The analysis contains every expected component."""
    result = analyzer.analyze_files(resume_dir / "resume_data_scientist.txt",
                                    job_dir / "job_data_scientist.txt")
    assert 0 <= result.similarity.score <= 1
    assert 0 <= result.ats.overall <= 100
    assert "Python" in result.skills.matched
    assert "Kubernetes" in result.skills.missing
    assert result.education.highest_level == "Bachelor"
    assert result.experience.required_years == 3
    assert result.recommendations.recommendations
    assert result.recommendations.strengths


def test_text_analysis_and_reports(analyzer: ResumeAnalyzer) -> None:
    """Pasted text works and both report formats render."""
    result = analyzer.analyze_text(
        "Python developer with Docker. 2 years of experience. Bachelor of Science in Computer Science.",
        "Looking for a Python engineer with Docker and Kubernetes. 3+ years of experience. "
        "Bachelor's degree in Computer Science.")
    markdown = build_markdown_report(result)
    assert "Overall ATS Score" in markdown and "Kubernetes" in markdown
    payload = json.loads(build_json_report(result))
    assert payload["ats"]["overall"] == result.ats.overall
    assert payload["skills"]["missing"] == ["Kubernetes"]
