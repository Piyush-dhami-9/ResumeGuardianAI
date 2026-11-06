"""Abstract base class shared by every document reader."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import BinaryIO, Union

from src.utils.exceptions import DocumentParsingError, EmptyDocumentError
from src.utils.logger import get_logger
from src.utils.text_utils import clean_extracted_text

#: Anything a reader can consume: a path, raw bytes or a binary file object
#: (e.g. Streamlit's ``UploadedFile``).
DocumentSource = Union[str, Path, bytes, BinaryIO]

logger = get_logger(__name__)


class BaseReader(ABC):
    """Template-method base class: load bytes → extract → clean → validate.

    Subclasses only implement :meth:`_extract_text`, which keeps loading,
    cleaning and error handling in one place (no duplicated code).
    """

    #: File extensions handled by the reader (lower-case, with a dot).
    extensions: tuple[str, ...] = ()

    def read(self, source: DocumentSource) -> str:
        """Extract clean plain text from ``source``.

        Args:
            source: File path, raw bytes or a binary file-like object.

        Returns:
            Cleaned plain text.

        Raises:
            DocumentParsingError: If the document cannot be decoded.
            EmptyDocumentError: If the document contains no text.
        """
        data = self.load_bytes(source)
        try:
            raw_text = self._extract_text(data)
        except DocumentParsingError:
            raise
        except Exception as exc:  # third-party libraries raise many types
            logger.exception("%s failed to parse document", type(self).__name__)
            raise DocumentParsingError(
                f"{type(self).__name__} could not read the document: {exc}"
            ) from exc

        text = clean_extracted_text(raw_text)
        if not text:
            raise EmptyDocumentError("No readable text was found in the document.")
        logger.info("%s extracted %d characters", type(self).__name__, len(text))
        return text

    @staticmethod
    def load_bytes(source: DocumentSource) -> bytes:
        """Normalise any supported source into raw bytes.

        Args:
            source: File path, raw bytes or a binary file-like object.

        Returns:
            The document's bytes.

        Raises:
            DocumentParsingError: If the source cannot be read.
        """
        if isinstance(source, bytes):
            return source
        if isinstance(source, (str, Path)):
            path = Path(source)
            if not path.is_file():
                raise DocumentParsingError(f"File not found: {path}")
            return path.read_bytes()
        if hasattr(source, "read"):
            if hasattr(source, "seek"):
                source.seek(0)
            data = source.read()
            if isinstance(data, str):
                return data.encode("utf-8")
            return data
        raise DocumentParsingError(f"Unsupported source type: {type(source).__name__}")

    @abstractmethod
    def _extract_text(self, data: bytes) -> str:
        """Return raw (uncleaned) text from the document's bytes."""
