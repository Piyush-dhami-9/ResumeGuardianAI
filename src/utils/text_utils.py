"""Small, dependency-free text helpers shared across modules."""

from __future__ import annotations

import re
import unicodedata

_WHITESPACE_RE = re.compile(r"[ \t\f\v ]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")

#: Characters that commonly appear when copying from PDFs/Word and their ASCII form.
_CHAR_REPLACEMENTS = {
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "–": "-", "—": "-", "•": "-", "●": "-",
    "▪": "-", "": "-", "‣": "-", "·": "-",
    "ﬁ": "fi", "ﬂ": "fl",
}
_CHAR_TABLE = str.maketrans(_CHAR_REPLACEMENTS)


def clean_extracted_text(text: str) -> str:
    """Normalise raw text extracted from any document format.

    Keeps line structure (useful for section detection) while normalising
    unicode, bullets, smart quotes and redundant whitespace.

    Args:
        text: Raw text returned by a reader.

    Returns:
        Cleaned text with consistent line breaks.
    """
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text).translate(_CHAR_TABLE)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [_WHITESPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    return _BLANK_LINES_RE.sub("\n\n", "\n".join(lines)).strip()


def normalize_whitespace(text: str) -> str:
    """Collapse every run of whitespace (including newlines) to one space."""
    return re.sub(r"\s+", " ", text).strip()


def word_count(text: str) -> int:
    """Return the number of whitespace-delimited words in ``text``."""
    return len(text.split())
