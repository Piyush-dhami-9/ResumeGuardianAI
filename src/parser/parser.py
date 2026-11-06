"""Universal document parser: detects file type and dispatches to a reader."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.config import (
    DEFAULT_LIMITS,
    SUPPORTED_JOB_EXTENSIONS,
    TRUSTED_DOCUMENT_ROOTS,
    SecurityLimits,
)
from src.parser.base_reader import BaseReader, DocumentSource
from src.parser.docx_reader import DocxReader
from src.parser.image_reader import ImageReader
from src.parser.pdf_reader import PdfReader
from src.parser.txt_reader import TxtReader
from src.utils.exceptions import (
    DocumentLimitError,
    DocumentParsingError,
    EmptyDocumentError,
    UnsafePathError,
    UnsupportedFileTypeError,
)
from src.utils.logger import get_logger
from src.utils.privacy import document_id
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
        limits: SecurityLimits | None = None,
        allowed_roots: tuple[Path, ...] | None = None,
    ) -> None:
        """Build the extension → reader registry.

        Args:
            readers: Custom readers (defaults to PDF, DOCX, TXT and image readers).
            allowed_extensions: Restrict accepted types (e.g. job descriptions).
            limits: Resource limits (defaults to :data:`src.config.DEFAULT_LIMITS`).
            allowed_roots: Directories from which paths may be read (defaults to
                the bundled ``data/`` directory). Uploads never use paths.
        """
        self.limits = limits or DEFAULT_LIMITS
        self.allowed_roots = tuple(Path(root).resolve() for root in
                                   (allowed_roots if allowed_roots is not None else TRUSTED_DOCUMENT_ROOTS))
        image_reader = ImageReader(limits=self.limits)
        readers = readers or [PdfReader(ocr_reader=image_reader, limits=self.limits),
                              DocxReader(), TxtReader(), image_reader]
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
            # The user's own extension is not echoed back (it is untrusted input).
            raise UnsupportedFileTypeError(
                "Unsupported file type",
                user_message=f"This file format is not supported. Supported formats: {allowed}.",
            )
        if sniffed and extension and detected != extension:
            logger.warning("doc=%s content looks like %s; parsing it as such",
                           document_id(filename), sniffed)
        return detected

    def parse(self, source: DocumentSource, filename: str | None = None) -> ParsedDocument:
        """Parse a document of any supported type.

        Args:
            source: Bytes or a file-like object (e.g. a Streamlit upload), or a
                path inside one of :attr:`allowed_roots` (bundled samples).
            filename: Original filename; inferred from paths/uploads if omitted.

        Returns:
            A :class:`ParsedDocument` with cleaned text.

        Raises:
            UnsafePathError: For paths outside the approved directories.
            UnsupportedFileTypeError: For unsupported formats.
            DocumentLimitError: When the file exceeds a resource limit.
            DocumentParsingError: When decoding fails.
            EmptyDocumentError: When no text is found.
        """
        if isinstance(source, (str, Path)):
            path = self._resolve_trusted_path(source)
            filename = filename or path.name
            data = BaseReader.load_bytes(path.read_bytes(), max_bytes=self.limits.max_upload_bytes)
        else:
            filename = filename or getattr(source, "name", None)
            data = BaseReader.load_bytes(source, max_bytes=self.limits.max_upload_bytes)
        if not data:
            raise EmptyDocumentError("Empty upload", user_message="The uploaded file is empty.")

        file_type = self.detect_file_type(data, filename)
        logger.info("parse doc=%s type=%s bytes=%d", document_id(filename), file_type, len(data))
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
            raise EmptyDocumentError("Empty pasted text", user_message="The pasted text is empty.")
        return ParsedDocument(text=cleaned, source_name=source_name, file_type="text")

    def _resolve_trusted_path(self, source: str | Path) -> Path:
        """Resolve ``source`` and ensure it is a file inside an approved root.

        ``Path.resolve`` normalises ``..`` and follows symlinks, so traversal
        and symlinks pointing outside a root are both caught by the
        containment check.

        Raises:
            UnsafePathError: If the resolved path is outside every root.
            DocumentParsingError: If it does not exist or is not a file.
        """
        resolved = Path(source).resolve()
        if not any(resolved.is_relative_to(root) for root in self.allowed_roots):
            raise UnsafePathError("Path outside approved document roots")
        if not resolved.exists():
            raise DocumentParsingError("File not found", user_message="The file could not be found.")
        if not resolved.is_file():
            raise DocumentParsingError("Not a regular file", user_message="The selected path is not a file.")
        if resolved.stat().st_size > self.limits.max_upload_bytes:
            raise DocumentLimitError(
                "File exceeds size limit",
                user_message=f"File is too large. Maximum size is "
                             f"{self.limits.max_upload_bytes // 1_048_576} MB.")
        return resolved


def build_resume_parser() -> DocumentParser:
    """Parser accepting every resume format (PDF, DOCX, TXT, JPG, PNG)."""
    return DocumentParser()


def build_job_parser() -> DocumentParser:
    """Parser accepting job-description formats (PDF, DOCX, TXT)."""
    return DocumentParser(allowed_extensions=SUPPORTED_JOB_EXTENSIONS)
