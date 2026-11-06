"""Tests for preprocessing, TF-IDF, similarity and extraction."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from src.nlp.extractor import SkillExtractor, load_skill_database
from src.nlp.preprocess import TextPreprocessor
from src.nlp.profile_extractor import EducationExtractor, ExperienceExtractor
from src.nlp.sections import split_sections
from src.nlp.similarity import SimilarityEngine, similarity_percentage
from src.nlp.vectorizer import TfidfFeatureExtractor


# ----------------------------------------------------------- preprocessing
@pytest.fixture(scope="module")
def pre() -> TextPreprocessor:
    """Default preprocessor."""
    return TextPreprocessor()


def test_preprocess_pipeline_steps(pre: TextPreprocessor) -> None:
    """Lowercase, stopwords, punctuation and lemmatization are all applied."""
    out = pre.preprocess("The Engineers were BUILDING scalable APIs, and deploying Models!!")
    assert out == out.lower()
    assert "the" not in out.split() and "were" not in out.split()
    assert "," not in out and "!" not in out
    assert "build" in out.split() and "model" in out.split()


def test_tech_terms_survive(pre: TextPreprocessor) -> None:
    """C++, C#, Node.js and CI/CD are not destroyed by punctuation removal."""
    tokens = pre.tokens("Expert in C++, C#, Node.js and CI/CD")
    assert {"cplusplus", "csharp", "nodejs", "cicd"} <= set(tokens)


def test_protected_terms_not_lemmatized(pre: TextPreprocessor) -> None:
    """'data' must not become 'datum'; 'aws' must not become 'aw'."""
    tokens = pre.tokens("data pipelines on AWS")
    assert "data" in tokens and "aws" in tokens


def test_whitespace_and_empty(pre: TextPreprocessor) -> None:
    """Whitespace is normalised and empty text returns an empty string."""
    assert "  " not in pre.preprocess("python \n\n\t   sql")
    assert pre.preprocess("") == ""
    assert pre.preprocess("!!! ... ???") == ""


def test_preprocessor_without_lemmatization() -> None:
    """Steps can be disabled independently."""
    assert TextPreprocessor(lemmatize=False).preprocess("deploying models") == "deploying models"


# ------------------------------------------------------- tf-idf/similarity
def test_vectorizer_returns_aligned_vectors() -> None:
    """Both vectors share the fitted vocabulary."""
    result = TfidfFeatureExtractor().fit_transform("python sql docker", "python aws docker")
    assert result.resume_vector.shape == result.job_vector.shape == (1, result.vocabulary_size)
    assert ("aws", pytest.approx(result.missing_job_terms()[0][1])) == result.missing_job_terms()[0]
    assert {t for t, _ in result.shared_terms()} == {"python", "docker"}


def test_vectorizer_handles_empty_documents() -> None:
    """Empty input yields zero-length vectors and 0 similarity, not an exception."""
    result = TfidfFeatureExtractor().fit_transform("", "")
    assert result.vocabulary_size == 0
    assert SimilarityEngine.compare(result.resume_vector, result.job_vector).score == 0.0


def test_similarity_bounds() -> None:
    """Identical docs score 1, disjoint docs score 0."""
    vec = TfidfFeatureExtractor()
    same = vec.fit_transform("python docker", "python docker")
    assert SimilarityEngine.compare(same.resume_vector, same.job_vector).score == pytest.approx(1.0)
    disjoint = vec.fit_transform("python", "marketing")
    result = SimilarityEngine.compare(disjoint.resume_vector, disjoint.job_vector)
    assert result.score == 0.0 and result.percentage == 0.0
    assert similarity_percentage(0.4567) == 45.67


def test_similarity_dimension_mismatch() -> None:
    """Vectors of different length are rejected."""
    with pytest.raises(ValueError):
        SimilarityEngine.compare(np.ones((1, 3)), np.ones((1, 4)))


# ------------------------------------------------------------------ skills
def test_skill_database_size() -> None:
    """The database ships with at least 150 skills."""
    assert len(load_skill_database()) >= 150


@pytest.fixture(scope="module")
def extractor() -> SkillExtractor:
    """Skill extractor backed by the bundled database."""
    return SkillExtractor()


def test_skill_aliases_and_special_characters(extractor: SkillExtractor) -> None:
    """Aliases (k8s, sklearn) and symbols (C++, C#, .NET) are recognised."""
    found = extractor.extract("Used k8s, sklearn, C++ and C# with .NET; built REST APIs in Node.js")
    assert {"Kubernetes", "Scikit-learn", "C++", "C#", "ASP.NET", "REST APIs", "Node.js"} <= set(found)


def test_skill_false_positives_avoided(extractor: SkillExtractor) -> None:
    """Ambiguous words do not trigger skills."""
    found = extractor.extract(
        "I excel at R&D and C-level communication. The rest is history. "
        "John R. Smith, CV attached. Java developer.")
    assert "R" not in found and "C" not in found and "Excel" not in found
    assert "JavaScript" not in found and "Java" in found


def test_required_vs_preferred(extractor: SkillExtractor) -> None:
    """Skills under 'Nice to have' are preferred and weigh less."""
    job = "Requirements:\n- Python and SQL\n\nNice to have:\n- Docker\n- Kubernetes is a plus"
    analysis = extractor.analyze("Python and Docker", job)
    assert analysis.matched == ["Python", "Docker"]
    assert analysis.missing_required == ["SQL"]
    assert analysis.missing_preferred == ["Kubernetes"]
    assert analysis.weighted_coverage == pytest.approx((1 + 0.5) / (1 + 1 + 0.5 + 0.5))


def test_additional_skills(extractor: SkillExtractor) -> None:
    """Resume skills not requested by the job are reported as additional."""
    analysis = extractor.analyze("Python, Tableau, Figma", "Python required")
    assert set(analysis.additional) == {"Tableau", "Figma"}


# ---------------------------------------------------------------- sections
def test_split_sections() -> None:
    """Headings are recognised regardless of case and trailing colons."""
    sections = split_sections("Jane\nWORK EXPERIENCE:\nEngineer\nEducation\nBSc")
    assert sections["header"] == "Jane"
    assert sections["experience"] == "Engineer"
    assert sections["education"] == "BSc"


# --------------------------------------------------------------- education
EDU_JOB = "Bachelor's or Master's degree in Computer Science or a related field."


@pytest.mark.parametrize(("resume", "level", "score"), [
    ("EDUCATION\nM.Sc in Computer Science", "Master", 1.0),
    ("EDUCATION\nB.Tech in Computer Science", "Bachelor", 1.0),
    ("EDUCATION\nB.Sc in Physics", "Bachelor", 0.8 + 0.2 * 0.75),
    ("EDUCATION\nDiploma in Computer Science", "Diploma", 0.8 * 2 / 4 + 0.2),
])
def test_education_scoring(resume: str, level: str, score: float) -> None:
    """Degree level and field combine into the education score."""
    result = EducationExtractor().analyze(resume, EDU_JOB)
    assert result.required_level == "Bachelor"
    assert result.highest_level == level
    assert result.score == pytest.approx(score)


def test_scrum_master_is_not_a_degree() -> None:
    """Certifications containing 'Master' are not degrees."""
    result = EducationExtractor().analyze("Certified Scrum Master. MS Office.", EDU_JOB)
    assert result.highest_level is None
    assert result.score == 0.0  # no degree and no field of study


# -------------------------------------------------------------- experience
@pytest.fixture()
def experience() -> ExperienceExtractor:
    """Experience extractor with a fixed 'today'."""
    return ExperienceExtractor(today=date(2025, 1, 15))


def test_required_years_parsing(experience: ExperienceExtractor) -> None:
    """Ranges use the lower bound; word numbers are understood; max wins."""
    job = "3-5 years of experience with Python.\nAt least two years experience in AWS."
    assert experience.required_years(job) == 3
    assert experience.required_years("Five+ years of professional experience") == 5
    assert experience.required_years("Founded 20 years ago. Great benefits.") is None


def test_timeline_merges_overlaps(experience: ExperienceExtractor) -> None:
    """Overlapping roles are not double counted; education dates are ignored."""
    resume = ("EXPERIENCE\nEngineer | Jan 2022 - Present\nContractor | Jun 2022 - Dec 2022\n"
              "EDUCATION\nB.Tech 2017 - 2021")
    result = experience.analyze(resume, "2+ years of experience")
    assert result.timeline_years == pytest.approx(37 / 12, abs=0.05)  # Jan 2022 – Jan 2025
    assert len(result.date_ranges) == 2
    assert result.score == 1.0


def test_experience_partial_credit(experience: ExperienceExtractor) -> None:
    """Credit is proportional to years when below the requirement."""
    result = experience.analyze("2 years of experience in Python", "4+ years of experience")
    assert result.resume_years == 2
    assert result.score == pytest.approx(0.5)
