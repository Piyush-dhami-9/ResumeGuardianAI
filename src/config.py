"""Central configuration for ResumeGuardian AI.

Every tunable constant (paths, scoring weights, thresholds) lives here so the
rest of the code base never hardcodes policy decisions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = PROJECT_ROOT / "data"
SKILLS_DB_PATH: Path = DATA_DIR / "skills" / "skills_database.csv"
SAMPLE_RESUME_DIR: Path = DATA_DIR / "resumes"
SAMPLE_JOB_DIR: Path = DATA_DIR / "jobs"

SUPPORTED_RESUME_EXTENSIONS: tuple[str, ...] = (
    ".pdf", ".docx", ".txt", ".jpg", ".jpeg", ".png",
)
SUPPORTED_JOB_EXTENSIONS: tuple[str, ...] = (".pdf", ".docx", ".txt")

#: Directories from which documents may be read by filesystem path. Uploads are
#: always parsed from memory; paths are only used for the bundled samples.
TRUSTED_DOCUMENT_ROOTS: tuple[Path, ...] = (DATA_DIR,)


@dataclass(frozen=True)
class SecurityLimits:
    """Resource limits applied to every document (central, overridable).

    Defaults are sized for resumes: a few letter/A4 pages, phone photos or
    300-DPI scans. Rendering cost grows with pixels, so pixel budgets rather
    than byte sizes bound the expensive steps.
    """

    #: Maximum upload size in bytes; must match ``.streamlit/config.toml``.
    max_upload_bytes: int = 10 * 1024 * 1024
    #: PDFs with more pages are rejected before any page is processed.
    max_pdf_pages: int = 30
    #: Maximum pages per PDF that may need OCR (no text layer).
    max_ocr_pages: int = 15
    #: Rendering resolution for OCR; 200 DPI is enough for resume-sized text.
    ocr_dpi: int = 200
    #: Below this DPI OCR is meaningless, so an oversized page is rejected.
    min_ocr_dpi: int = 72
    #: Pixel budget for one rendered PDF page (A4 at 200 DPI is ~3.9 MP).
    max_render_pixels: int = 12_000_000
    #: Pixel budget for all OCR rendering of one document (15 x ~4 MP pages).
    max_ocr_total_pixels: int = 60_000_000
    #: Maximum decoded pixels for an uploaded image (a 48 MP phone photo fits).
    max_image_pixels: int = 50_000_000
    #: Maximum width or height of an uploaded image in pixels.
    max_image_side: int = 12_000
    #: Small images are upscaled for OCR, but never by more than this factor.
    max_ocr_upscale: float = 4.0
    #: Seconds before a single Tesseract call is abandoned.
    ocr_timeout_seconds: int = 60

    def __post_init__(self) -> None:
        """Reject inconsistent limits early."""
        if min(self.max_upload_bytes, self.max_pdf_pages, self.max_ocr_pages, self.ocr_dpi,
               self.min_ocr_dpi, self.max_render_pixels, self.max_image_pixels,
               self.max_image_side, self.ocr_timeout_seconds) <= 0:
            raise ValueError("Security limits must be positive")
        if self.min_ocr_dpi > self.ocr_dpi:
            raise ValueError("min_ocr_dpi cannot exceed ocr_dpi")


DEFAULT_LIMITS = SecurityLimits()

#: Maximum accepted upload size in bytes (kept for backward compatibility).
MAX_FILE_SIZE_BYTES: int = DEFAULT_LIMITS.max_upload_bytes


@dataclass(frozen=True)
class ScoringWeights:
    """Relative weight of each ATS component. Weights must sum to 1.0."""

    similarity: float = 0.45
    skills: float = 0.30
    education: float = 0.15
    experience: float = 0.10

    def __post_init__(self) -> None:
        """Validate that the weights form a convex combination."""
        total = self.similarity + self.skills + self.education + self.experience
        if abs(total - 1.0) > 1e-9:
            raise ValueError(f"Scoring weights must sum to 1.0, got {total:.4f}")
        if min(self.similarity, self.skills, self.education, self.experience) < 0:
            raise ValueError("Scoring weights must be non-negative")

    def as_dict(self) -> dict[str, float]:
        """Return the weights keyed by component name."""
        return {
            "similarity": self.similarity,
            "skills": self.skills,
            "education": self.education,
            "experience": self.experience,
        }


@dataclass(frozen=True)
class ScoringPolicy:
    """Evidence-based rules used when a job description is silent on a criterion.

    These values are *policies*, not scores: they decide how much credit to give
    when the job does not state a requirement, and they are surfaced to the user
    in the explanation of every score.
    """

    #: Credit when the job states no education requirement but the resume lists one.
    education_unspecified_with_evidence: float = 1.0
    #: Credit when neither the job nor the resume mention education.
    education_unspecified_no_evidence: float = 0.6
    #: Share of the education score driven by degree level (rest = field of study).
    education_level_share: float = 0.8
    #: Field-of-study credit when the job accepts a "related field" and the resume
    #: lists a different STEM/quantitative field.
    related_field_credit: float = 0.75
    #: Credit when the job states no experience requirement but the resume shows some.
    experience_unspecified_with_evidence: float = 1.0
    #: Credit when neither document quantifies experience.
    experience_unspecified_no_evidence: float = 0.5
    #: Importance multiplier for skills listed under "preferred / nice to have".
    preferred_skill_weight: float = 0.5
    #: Importance multiplier for all other job skills.
    required_skill_weight: float = 1.0


@dataclass(frozen=True)
class ScoreBands:
    """Thresholds (in percent) used to label an overall ATS score."""

    excellent: float = 80.0
    good: float = 65.0
    fair: float = 50.0

    def label(self, score: float) -> str:
        """Return a human-readable band for a 0–100 score."""
        if score >= self.excellent:
            return "Excellent match"
        if score >= self.good:
            return "Good match"
        if score >= self.fair:
            return "Fair match"
        return "Needs improvement"


@dataclass(frozen=True)
class TfidfSettings:
    """Hyper-parameters for the TF-IDF vectorizer."""

    #: Unigrams: with only two documents, bigrams are mostly unique to one of
    #: them and dilute the cosine similarity of genuinely matching resumes.
    ngram_range: tuple[int, int] = (1, 1)
    sublinear_tf: bool = False
    min_df: int = 1
    max_features: int | None = 5000


@dataclass(frozen=True)
class AppConfig:
    """Top-level immutable configuration bundle."""

    weights: ScoringWeights = field(default_factory=ScoringWeights)
    policy: ScoringPolicy = field(default_factory=ScoringPolicy)
    bands: ScoreBands = field(default_factory=ScoreBands)
    tfidf: TfidfSettings = field(default_factory=TfidfSettings)
    skills_db_path: Path = SKILLS_DB_PATH


DEFAULT_CONFIG = AppConfig()

#: Ordinal ranking of degree levels used for education matching.
DEGREE_LEVELS: Mapping[str, int] = MappingProxyType({
    "High School": 1,
    "Diploma": 2,
    "Associate": 3,
    "Bachelor": 4,
    "Master": 5,
    "Doctorate": 6,
})
