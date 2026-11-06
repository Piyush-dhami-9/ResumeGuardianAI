"""Split a resume into its standard sections (experience, education, ...)."""

from __future__ import annotations

import re
from typing import Mapping

#: Canonical section → heading phrases that introduce it.
SECTION_HEADINGS: Mapping[str, tuple[str, ...]] = {
    "summary": ("summary", "professional summary", "profile", "objective",
                "career objective", "about me", "professional profile"),
    "experience": ("experience", "work", "work experience", "professional experience",
                   "employment", "employment history", "work history",
                   "internships", "internship", "career history", "relevant experience"),
    "education": ("education", "academic background", "academics",
                  "educational qualifications", "qualifications", "academic qualifications"),
    "skills": ("skills", "technical skills", "core skills", "key skills",
               "skills & tools", "technologies", "tech stack", "core competencies"),
    "projects": ("projects", "academic projects", "personal projects", "key projects",
                 "selected projects"),
    "certifications": ("certifications", "certificates", "licenses", "courses",
                       "certifications & courses"),
    "achievements": ("achievements", "awards", "honors", "accomplishments",
                     "awards & achievements"),
    "publications": ("publications", "research"),
}

_HEADING_LOOKUP: dict[str, str] = {
    phrase: section for section, phrases in SECTION_HEADINGS.items() for phrase in phrases
}
_HEADING_CLEAN_RE = re.compile(r"[^a-z& ]+")


def detect_heading(line: str) -> str | None:
    """Return the canonical section name if ``line`` is a section heading.

    A heading is a short line (≤ 5 words) whose text, ignoring punctuation and
    case, equals one of the known heading phrases.
    """
    stripped = line.strip()
    if not stripped or len(stripped.split()) > 5:
        return None
    key = _HEADING_CLEAN_RE.sub("", stripped.lower()).strip()
    key = re.sub(r"\s+", " ", key)
    return _HEADING_LOOKUP.get(key)


def split_sections(text: str) -> dict[str, str]:
    """Split text into ``{section_name: body}``.

    Text before the first heading is stored under ``"header"`` (normally the
    candidate's name and contact details). Repeated headings are concatenated.
    """
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for line in text.splitlines():
        heading = detect_heading(line)
        if heading:
            current = heading
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    joined = {name: "\n".join(lines).strip() for name, lines in sections.items()}
    return {name: body for name, body in joined.items() if body or name != "header"}
