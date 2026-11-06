"""Universal document parser: detects file type and dispatches to a reader."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.config import MAX_FILE_SIZE_BYTES, SUPPORTED_JOB_EXTENSIONS
from src.parser.base_reader import BaseReader, DocumentSource
from src.parser.docx_reader import DocxReader
from src.parser.image_reader import ImageReader
from src.parser.pdf_reader import PdfReader
from src.parser.txt_reader import TxtReader
from src.utils.exceptions import (
    DocumentParsingError,
    EmptyDocumentError,
    UnsupportedFileTypeError,
)
from src.utils.logger import get_logger
from src.utils.text_utils import clean_extracted_text, word_count

logger = get_logger(__name__)

#: Leading "magic" bytes used to sniff a file's real type.
_MAGIC_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"%PDF", ".pdf"),
    (b"PK\x03\x04", ".docx"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"\xff\xd8\xff", ".jpg"),
)


@dataclass(frozen=True)
class ParsedDocument:
    """Result of parsing any document into plain text."""

    text: str
    source_name: str
    file_type: str

    @property
    def word_count(self) -> int:
        """Number of words in the extracted text."""
        return word_count(self.text)

    @property
    def char_count(self) -> int:
        """Number of characters in the extracted text."""
        return len(self.text)


class DocumentParser:
    """Convert PDF, DOCX, TXT and image files into a single plain-text form.

    Example:
        >>> parser = DocumentParser()
        >>> doc = parser.parse("data/resumes/resume_data_scientist.pdf")
        >>> doc.file_type
        '.pdf'
    """

    def __init__(
        self,
        readers: list[BaseReader] | None = None,
        allowed_extensions: tuple[str, ...] | None = None,
    ) -> None:
        """Build the extension → reader registry.

        Args:
            readers: Custom readers (defaults to PDF, DOCX, TXT and image readers).
            allowed_extensions: Restrict accepted types (e.g. job descriptions).
        """
        image_reader = ImageReader()
        readers = readers or [PdfReader(ocr_reader=image_reader), DocxReader(), TxtReader(), image_reader]
        self._registry: dict[str, BaseReader] = {
            ext: reader for reader in readers for ext in reader.extensions
        }
        if allowed_extensions is not None:
            self._registry = {
                ext: reader for ext, reader in self._registry.items() if ext in allowed_extensions
            }

    @property
    def supported_extensions(self) -> tuple[str, ...]:
        """Extensions this parser accepts."""
        return tuple(sorted(self._registry))

    def detect_file_type(self, data: bytes, filename: str | None = None) -> str:
        """Determine a document's type from its extension and magic bytes.

        Magic bytes take precedence so that mislabelled files are still parsed
        correctly (e.g. a PDF saved as ``resume.txt``).

        Args:
            data: The document's raw bytes.
            filename: Optional original filename.

        Returns:
            The detected extension, e.g. ``".pdf"``.

        Raises:
            UnsupportedFileTypeError: If the type is unknown or not allowed.
        """
        sniffed = next((ext for magic, ext in _MAGIC_SIGNATURES if data.startswith(magic)), None)
        extension = Path(filename).suffix.lower() if filename else ""

        if sniffed == ".jpg" and extension in (".jpg", ".jpeg"):
            detected = extension  # both spellings map to the image reader
        else:
            detected = sniffed or extension or ".txt"

        if detected not in self._registry:
            allowed = ", ".join(self.supported_extensions)
            raise UnsupportedFileTypeError(
                f"Unsupported file type '{detected}'. Supported types: {allowed}"
            )
        if sniffed and extension and detected != extension:
            logger.warning("File '%s' looks like %s; parsing it as such", filename, sniffed)
        return detected

    def parse(self, source: DocumentSource, filename: str | None = None) -> ParsedDocument:
        """Parse a document of any supported type.

        Args:
            source: Path, bytes or file-like object (e.g. Streamlit upload).
            filename: Original filename; inferred from paths/uploads if omitted.

        Returns:
            A :class:`ParsedDocument` with cleaned text.

        Raises:
            UnsupportedFileTypeError: For unsupported formats.
            DocumentParsingError: When decoding fails or the file is too large.
            EmptyDocumentError: When no text is found.
        """
        filename = filename or self._infer_name(source)
        data = BaseReader.load_bytes(source)
        if len(data) > MAX_FILE_SIZE_BYTES:
            raise DocumentParsingError(
                f"File is too large ({len(data) / 1_048_576:.1f} MB). "
                f"Maximum size is {MAX_FILE_SIZE_BYTES // 1_048_576} MB."
            )
        if not data:
            raise EmptyDocumentError("The uploaded file is empty.")

        file_type = self.detect_file_type(data, filename)
        logger.info("Parsing '%s' as %s", filename, file_type)
        text = self._registry[file_type].read(data)
        return ParsedDocument(text=text, source_name=filename or "document", file_type=file_type)

    @staticmethod
    def parse_text(text: str, source_name: str = "pasted text") -> ParsedDocument:
        """Wrap pasted text in a :class:`ParsedDocument` after cleaning it.

        Raises:
            EmptyDocumentError: If the text is blank.
        """
        cleaned = clean_extracted_text(text or "")
        if not cleaned:
            raise EmptyDocumentError("The pasted text is empty.")
        return ParsedDocument(text=cleaned, source_name=source_name, file_type="text")

    @staticmethod
    def _infer_name(source: DocumentSource) -> str | None:
        """Best-effort filename for paths and file-like objects."""
        if isinstance(source, (str, Path)):
            return Path(source).name
        return getattr(source, "name", None)


def build_resume_parser() -> DocumentParser:
    """Parser accepting every resume format (PDF, DOCX, TXT, JPG, PNG)."""
    return DocumentParser()


def build_job_parser() -> DocumentParser:
    """Parser accepting job-description formats (PDF, DOCX, TXT)."""
    return DocumentParser(allowed_extensions=SUPPORTED_JOB_EXTENSIONS)
