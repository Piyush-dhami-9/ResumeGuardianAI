"""Plain-text reader with encoding detection and binary-content rejection."""

from __future__ import annotations

from src.parser.base_reader import BaseReader
from src.utils.exceptions import DocumentParsingError

#: Byte-order marks of UTF-16 text, which legitimately contains null bytes.
_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")
#: Control bytes that do occur in real text files (tab, LF, FF, CR, ESC).
_TEXT_CONTROL_BYTES = frozenset({9, 10, 12, 13, 27})
#: More than this share of other control bytes marks a file as binary.
_MAX_CONTROL_RATIO = 0.05
#: Only the start of the file is inspected; that is enough to spot binaries.
_SNIFF_BYTES = 8192

BINARY_MESSAGE = ("This file does not appear to be a text document. "
                  "Please upload a plain-text, PDF, Word or image file.")


def looks_binary(data: bytes) -> bool:
    """Return True for content that is clearly not text.

    Null bytes (outside UTF-16 text) or a high share of control characters are
    strong binary indicators; ordinary UTF-8, Windows-1252 and non-English text
    contain neither.
    """
    if data[:2] in _UTF16_BOMS:
        return False
    sample = data[:_SNIFF_BYTES]
    if b"\x00" in sample:
        return True
    controls = sum(1 for byte in sample if byte < 32 and byte not in _TEXT_CONTROL_BYTES)
    return bool(sample) and controls / len(sample) > _MAX_CONTROL_RATIO


class TxtReader(BaseReader):
    """Read ``.txt`` files, trying common encodings in order."""

    extensions = (".txt",)
    user_error_message = "The uploaded text file could not be read."
    #: Encodings attempted in order. ``latin-1`` never fails, so it is last; it
    #: is only reached for content that already passed the binary check.
    encodings: tuple[str, ...] = ("utf-8-sig", "utf-16", "cp1252", "latin-1")

    def _extract_text(self, data: bytes) -> str:
        """Reject binary content, then decode with the first working encoding."""
        if looks_binary(data):
            raise DocumentParsingError("Binary content in a .txt upload", user_message=BINARY_MESSAGE)
        # UTF-16 files start with a BOM; without one, skip it to avoid garbage.
        candidates = self.encodings if data[:2] in _UTF16_BOMS else tuple(
            enc for enc in self.encodings if enc != "utf-16"
        )
        for encoding in candidates:
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise DocumentParsingError("Unable to decode text file with any known encoding.")
