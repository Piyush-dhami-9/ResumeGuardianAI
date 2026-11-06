"""Abstract base class shared by every document reader."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import BinaryIO, Union

from src.utils.errors import diagnostic_summary
from src.utils.exceptions import (
    DocumentLimitError,
    DocumentParsingError,
    EmptyDocumentError,
    ResumeGuardianError,
    UnsafePathError,
)
from src.utils.logger import get_logger
from src.utils.text_utils import clean_extracted_text

#: Anything :class:`~src.parser.parser.DocumentParser` can consume: raw bytes, a
#: binary file object (e.g. Streamlit's ``UploadedFile``) or a path inside an
#: approved directory. Readers themselves accept only bytes and file objects.
DocumentSource = Union[str, Path, bytes, BinaryIO]

logger = get_logger(__name__)


class BaseReader(ABC):
    """Template-method base class: load bytes → extract → clean → validate.

    Subclasses only implement :meth:`_extract_text`, which keeps loading,
    cleaning and error handling in one place (no duplicated code).
    """

    #: File extensions handled by the reader (lower-case, with a dot).
    extensions: tuple[str, ...] = ()
    #: Safe message shown when this reader cannot decode a document.
    user_error_message: str = "The document could not be read."

    def read(self, source: DocumentSource) -> str:
        """Extract clean plain text from ``source``.

        Args:
            source: Raw bytes or a binary file-like object. Paths are refused;
                use :class:`~src.parser.parser.DocumentParser`, which checks
                them against the approved directories.

        Returns:
            Cleaned plain text.

        Raises:
            UnsafePathError: If given a filesystem path.
            DocumentParsingError: If the document cannot be decoded.
            DocumentLimitError: If a resource limit is exceeded.
            EmptyDocumentError: If the document contains no text.
        """
        data = self.load_bytes(source)
        try:
            raw_text = self._extract_text(data)
        except ResumeGuardianError:
            raise
        except Exception as exc:  # third-party libraries raise many types
            # Log the category and location only: exception messages from
            # document libraries can quote document content.
            logger.warning("parse_failed reader=%s error=%s", type(self).__name__,
                           diagnostic_summary(exc))
            raise DocumentParsingError(
                f"{type(self).__name__} failed with {type(exc).__name__}",
                user_message=self.user_error_message,
            ) from exc

        text = clean_extracted_text(raw_text)
        if not text:
            raise EmptyDocumentError(f"{type(self).__name__} found no text")
        logger.info("%s extracted %d characters", type(self).__name__, len(text))
        return text

    @staticmethod
    def load_bytes(source: DocumentSource, max_bytes: int | None = None) -> bytes:
        """Normalise bytes or a file-like object into raw bytes.

        Args:
            source: Raw bytes or a binary file-like object.
            max_bytes: If given, refuse to read more than this many bytes.

        Returns:
            The document's bytes.

        Raises:
            UnsafePathError: If ``source`` is a filesystem path.
            DocumentLimitError: If the content exceeds ``max_bytes``.
            DocumentParsingError: If the source cannot be read.
        """
        if isinstance(source, (str, Path)):
            raise UnsafePathError("Readers do not open filesystem paths; use DocumentParser")
        if isinstance(source, (bytes, bytearray, memoryview)):
            data = bytes(source)
        elif hasattr(source, "read"):
            declared = getattr(source, "size", None)
            if max_bytes is not None and isinstance(declared, int) and declared > max_bytes:
                raise _too_large(declared, max_bytes)
            if hasattr(source, "seek"):
                source.seek(0)
            raw = source.read() if max_bytes is None else source.read(max_bytes + 1)
            data = raw.encode("utf-8") if isinstance(raw, str) else bytes(raw)
        else:
            raise DocumentParsingError(f"Unsupported source type: {type(source).__name__}")
        if max_bytes is not None and len(data) > max_bytes:
            raise _too_large(len(data), max_bytes)
        return data

    @abstractmethod
    def _extract_text(self, data: bytes) -> str:
        """Return raw (uncleaned) text from the document's bytes."""


def _too_large(size: int, limit: int) -> DocumentLimitError:
    """Build the error for an oversized document."""
    message = (f"File is too large ({size / 1_048_576:.1f} MB). "
               f"Maximum size is {limit // 1_048_576} MB.")
    return DocumentLimitError(message, user_message=message)
