"""Duplicate and near-duplicate document detection (leakage prevention, audit H2).

Three levels, from strict to loose:

* ``exact``: identical extracted text (``text_sha256``).
* ``normalised``: identical after Unicode NFKC, case folding, removal of bullet
  glyphs, and collapsing every run of whitespace (including line endings) to one
  space. Re-saved, re-wrapped or re-bulleted copies of one document match here.
* ``near``: Jaccard similarity of word 5-shingles at or above
  :data:`NEAR_DUPLICATE_THRESHOLD`. Shared templates and lightly edited copies
  match here; this level is reported as a warning for human review because two
  legitimately different documents can share a template.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from itertools import combinations

#: Jaccard similarity of word 5-shingles at or above which documents are flagged.
NEAR_DUPLICATE_THRESHOLD = 0.8
#: Shingle size (words).
SHINGLE_SIZE = 5
#: Documents with fewer shingles are too short for a meaningful near-duplicate test.
MIN_SHINGLES = 10

_BULLETS = re.compile(r"[•‣▪▫●◦⁃∙·■□–—−*•▪●◦‣]+")
#: ASCII "-" or "+" used as a bullet at the start of a line.
_LINE_BULLET = re.compile(r"(?m)^[ \t]*[-+][ \t]+")
_WHITESPACE = re.compile(r"\s+")
_WORD = re.compile(r"\w+")


def normalise(text: str) -> str:
    """Canonical form used for normalised-duplicate detection."""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = _LINE_BULLET.sub(" ", text)
    text = _BULLETS.sub(" ", text)
    return _WHITESPACE.sub(" ", text).strip()


def normalised_sha256(text: str) -> str:
    """Hash of :func:`normalise` (``text``)."""
    return hashlib.sha256(normalise(text).encode("utf-8")).hexdigest()


def shingles(text: str, size: int = SHINGLE_SIZE) -> frozenset[tuple[str, ...]]:
    """Word ``size``-grams of the normalised text."""
    words = _WORD.findall(normalise(text))
    return frozenset(tuple(words[i:i + size]) for i in range(max(len(words) - size + 1, 0)))


def jaccard(a: frozenset[tuple[str, ...]], b: frozenset[tuple[str, ...]]) -> float:
    """Jaccard similarity of two shingle sets (0 when both are empty)."""
    union = len(a | b)
    return len(a & b) / union if union else 0.0


@dataclass(frozen=True)
class Duplicate:
    """Two documents of the same kind whose content matches."""

    folder: str
    first: tuple[str, str]  # (split, id)
    second: tuple[str, str]
    level: str  # exact | normalised | near
    similarity: float

    @property
    def crosses_splits(self) -> bool:
        return self.first[0] != self.second[0]

    def describe(self) -> str:
        how = {"exact": "identical extracted text", "normalised": "identical text after normalising case, "
               "bullets and whitespace", "near": f"near-duplicate text (5-shingle Jaccard {self.similarity:.2f})"}
        return (f"{self.folder}: {self.first[0]} '{self.first[1]}' and {self.second[0]} '{self.second[1]}' "
                f"have {how[self.level]}")


def find_duplicates(folder: str, texts: dict[tuple[str, str], str],
                    threshold: float = NEAR_DUPLICATE_THRESHOLD) -> list[Duplicate]:
    """Every pair of documents in ``texts`` ((split, id) -> text) that match.

    Each pair is reported once, at its strictest matching level.
    """
    exact = {key: hashlib.sha256(text.encode("utf-8")).hexdigest() for key, text in texts.items()}
    norm = {key: normalised_sha256(text) for key, text in texts.items()}
    shing = {key: shingles(text) for key, text in texts.items()}
    found: list[Duplicate] = []
    for a, b in combinations(sorted(texts), 2):
        if exact[a] == exact[b]:
            found.append(Duplicate(folder, a, b, "exact", 1.0))
        elif norm[a] == norm[b]:
            found.append(Duplicate(folder, a, b, "normalised", 1.0))
        elif min(len(shing[a]), len(shing[b])) >= MIN_SHINGLES:
            similarity = jaccard(shing[a], shing[b])
            if similarity >= threshold:
                found.append(Duplicate(folder, a, b, "near", similarity))
    return found
