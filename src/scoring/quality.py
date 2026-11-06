"""Resume quality heuristics used by the recommendation engine."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.nlp.sections import split_sections
from src.utils.text_utils import word_count

#: Strong action verbs recruiters and ATS guides recommend opening bullets with.
ACTION_VERBS: frozenset[str] = frozenset({
    "achieved", "analyzed", "architected", "automated", "built", "collaborated",
    "created", "decreased", "delivered", "deployed", "designed", "developed",
    "drove", "engineered", "established", "implemented", "improved", "increased",
    "launched", "led", "managed", "mentored", "migrated", "optimized", "optimised",
    "orchestrated", "reduced", "refactored", "resolved", "scaled", "spearheaded",
    "streamlined", "trained", "transformed", "published", "researched", "owned",
})

_METRIC_RE = re.compile(
    r"(\d+(?:\.\d+)?\s*(?:%|percent|x\b|k\b|m\b|ms\b|hrs?\b|hours\b|users\b|customers\b))"
    r"|([$€£₹]\s?\d)|(\b\d{2,}(?:,\d{3})*\b)", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE_RE = re.compile(r"(\+?\d[\d\s().-]{8,}\d)")
_LINKEDIN_RE = re.compile(r"linkedin\.com/|linkedin", re.IGNORECASE)
_GITHUB_RE = re.compile(r"github\.com/|github:|\bgithub\b|portfolio", re.IGNORECASE)

#: Sections every technical resume is expected to have.
EXPECTED_SECTIONS: tuple[str, ...] = ("summary", "skills", "experience", "education", "projects")


@dataclass
class ResumeQuality:
    """Observable quality signals of a resume."""

    word_count: int = 0
    bullet_count: int = 0
    quantified_lines: int = 0
    action_verbs_used: list[str] = field(default_factory=list)
    sections_found: list[str] = field(default_factory=list)
    has_email: bool = False
    has_phone: bool = False
    has_linkedin: bool = False
    has_github: bool = False

    @property
    def missing_sections(self) -> list[str]:
        """Expected sections that were not detected."""
        return [s for s in EXPECTED_SECTIONS if s not in self.sections_found]


def assess_resume_quality(resume_text: str) -> ResumeQuality:
    """Compute :class:`ResumeQuality` signals for raw resume text."""
    sections = split_sections(resume_text)
    # The header holds contact details whose digits are not achievements.
    body = "\n".join(text for name, text in sections.items() if name != "header") or resume_text
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    bullets = [ln for ln in lines if ln[:1] in "-*•▪" or len(ln.split()) >= 6]
    quantified = [
        ln for ln in bullets
        if _METRIC_RE.search(_PHONE_RE.sub("", _YEAR_RE.sub("", ln)))
    ]
    words = {w.strip(".,;:()").lower() for w in resume_text.split()}
    return ResumeQuality(
        word_count=word_count(resume_text),
        bullet_count=len(bullets),
        quantified_lines=len(quantified),
        action_verbs_used=sorted(words & ACTION_VERBS),
        sections_found=[s for s in sections if s != "header"],
        has_email=bool(_EMAIL_RE.search(resume_text)),
        has_phone=bool(_PHONE_RE.search(resume_text)),
        has_linkedin=bool(_LINKEDIN_RE.search(resume_text)),
        has_github=bool(_GITHUB_RE.search(resume_text)),
    )
