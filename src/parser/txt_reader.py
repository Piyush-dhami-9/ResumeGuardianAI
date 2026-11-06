"""Plain-text reader with robust encoding detection."""

from __future__ import annotations

from src.parser.base_reader import BaseReader
from src.utils.exceptions import DocumentParsingError


class TxtReader(BaseReader):
    """Read ``.txt`` files, trying common encodings in order."""

    extensions = (".txt",)
    #: Encodings attempted in order. ``latin-1`` never fails, so it is last.
    encodings: tuple[str, ...] = ("utf-8-sig", "utf-16", "cp1252", "latin-1")

    def _extract_text(self, data: bytes) -> str:
        """Decode bytes using the first encoding that succeeds."""
        # UTF-16 files start with a BOM; without one, skip it to avoid garbage.
        candidates = self.encodings if data[:2] in (b"\xff\xfe", b"\xfe\xff") else tuple(
            enc for enc in self.encodings if enc != "utf-16"
        )
        for encoding in candidates:
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise DocumentParsingError("Unable to decode text file with any known encoding.")
