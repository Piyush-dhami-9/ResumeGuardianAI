"""Shared pytest fixtures."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.pipeline import ResumeAnalyzer  # noqa: E402

RESUME_DIR = ROOT / "data" / "resumes"
JOB_DIR = ROOT / "data" / "jobs"


@pytest.fixture(scope="session")
def analyzer() -> ResumeAnalyzer:
    """A single analyzer shared by all tests (loading spaCy is slow)."""
    return ResumeAnalyzer()


@pytest.fixture(scope="session")
def resume_dir() -> Path:
    """Directory containing the sample resumes."""
    return RESUME_DIR


@pytest.fixture(scope="session")
def job_dir() -> Path:
    """Directory containing the sample job descriptions."""
    return JOB_DIR
