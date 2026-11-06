"""Split a job description into sentences tagged *required* or *preferred*.

Rules, applied in order for every sentence:

1. A sentence containing a preferred marker ("preferred", "nice to have",
   "a plus", "bonus", ...) is **preferred**.
2. Otherwise a sentence containing a required marker ("required", "must have",
   ...) is **required**.
3. Otherwise it inherits the state of the enclosing block. A block starts at a
   heading: headings with a preferred marker open a preferred block; **any
   other heading** (with or without a colon) closes it.

A line is a heading when it is short, not a bullet, holds no content (no skill
or degree mention, as decided by the caller), and either ends with ":", is
upper-case, or is a capitalised phrase without sentence punctuation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

PREFERRED_MARKERS = re.compile(
    r"\b(preferred|preferably|nice[\s-]to[\s-]have|bonus|a plus|is a plus|desirable|"
    r"good to have|optional|advantageous|not required|ideally)\b",
    re.IGNORECASE,
)
REQUIRED_MARKERS = re.compile(
    r"\b(required|requirements?|must[\s-]have|must|minimum qualifications|"
    r"basic qualifications|what you need|you have|essential|mandatory)\b",
    re.IGNORECASE,
)

_SENTENCE_SPLIT = re.compile(r"(?<=[.;!?])\s+")
_BULLET_START = ("-", "*", "•", "▪", "◦")

#: Callback deciding whether ``text[start:end]`` contains real content.
ContentCheck = Callable[[int, int], bool]


@dataclass(frozen=True)
class JobUnit:
    """A sentence of the job description and whether it is optional."""

    start: int
    end: int
    text: str
    preferred: bool


def looks_like_heading(line: str, has_content: bool) -> bool:
    """Return True if ``line`` is a section heading rather than content."""
    stripped = line.strip()
    if not stripped or has_content or stripped.startswith(_BULLET_START):
        return False
    if len(stripped.split()) > 6:
        return False
    if stripped.endswith(":") or (stripped.isupper() and any(c.isalpha() for c in stripped)):
        return True
    return stripped[0].isupper() and not re.search(r"[.,;!?]", stripped)


def classify_units(text: str, has_content: ContentCheck) -> list[JobUnit]:
    """Split ``text`` into sentences and classify each as required/preferred.

    Args:
        text: Raw job-description text.
        has_content: ``has_content(start, end)`` returns True when the slice
            contains a skill/degree mention (such lines are never headings).
    """
    units: list[JobUnit] = []
    in_preferred_block = False
    offset = 0
    for line in text.split("\n"):
        line_start, line_end = offset, offset + len(line)
        offset = line_end + 1
        if not line.strip():
            continue
        if looks_like_heading(line, has_content(line_start, line_end)):
            in_preferred_block = bool(PREFERRED_MARKERS.search(line))
            continue
        cursor = 0
        for piece in _SENTENCE_SPLIT.split(line):
            rel = line.index(piece, cursor)
            cursor = rel + len(piece)
            if PREFERRED_MARKERS.search(piece):
                preferred = True
            elif REQUIRED_MARKERS.search(piece):
                preferred = False
            else:
                preferred = in_preferred_block
            units.append(JobUnit(line_start + rel, line_start + cursor, piece, preferred))
    return units


def unit_at(units: list[JobUnit], position: int) -> JobUnit | None:
    """Return the unit containing ``position`` (None if it is in a heading)."""
    for unit in units:
        if unit.start <= position < unit.end:
            return unit
    return None
