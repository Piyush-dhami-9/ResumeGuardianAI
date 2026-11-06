"""Microsoft Word (.docx) reader using python-docx."""

from __future__ import annotations

import io

from docx import Document

from src.parser.base_reader import BaseReader


class DocxReader(BaseReader):
    """Extract paragraphs *and* tables from ``.docx`` documents.

    Many resumes use tables for layout, so table cells are read in document
    order alongside regular paragraphs.
    """

    extensions = (".docx",)
    user_error_message = ("The uploaded Word document could not be read. "
                          "Please check that it is a valid .docx file.")

    def _extract_text(self, data: bytes) -> str:
        """Return the text of every paragraph and table cell."""
        document = Document(io.BytesIO(data))
        parts: list[str] = [p.text for p in document.paragraphs if p.text.strip()]

        for table in document.tables:
            for row in table.rows:
                seen: set[str] = set()
                cells: list[str] = []
                for cell in row.cells:
                    text = cell.text.strip()
                    # Merged cells repeat their text; keep the first copy only.
                    if text and text not in seen:
                        seen.add(text)
                        cells.append(text)
                if cells:
                    parts.append(" | ".join(cells))

        for section in document.sections:
            for paragraph in section.header.paragraphs:
                if paragraph.text.strip():
                    parts.insert(0, paragraph.text)
        return "\n".join(parts)
