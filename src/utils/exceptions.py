"""Custom exception hierarchy so callers can handle failures precisely.

Every error carries two messages:

* ``str(exc)`` is the **internal** message for developers and logs. It never
  contains document text, but it may name internal components.
* ``exc.user_message`` is a **safe, user-facing** sentence that never contains
  raw library errors, file paths or document content. The UI shows only this.
"""

from __future__ import annotations


class ResumeGuardianError(Exception):
    """Base class for every error raised by ResumeGuardian AI."""

    default_user_message = "The document could not be processed."

    def __init__(self, message: str = "", *, user_message: str | None = None) -> None:
        """Create the error.

        Args:
            message: Internal diagnostic message (defaults to the user message).
            user_message: Safe text for the UI (defaults to the class default).
        """
        self.user_message = user_message or self.default_user_message
        super().__init__(message or self.user_message)


class UnsupportedFileTypeError(ResumeGuardianError):
    """Raised when a document's type is not supported."""

    default_user_message = "This file format is not supported."


class DocumentParsingError(ResumeGuardianError):
    """Raised when a supported document cannot be read or decoded."""

    default_user_message = "The document could not be read."


class EmptyDocumentError(ResumeGuardianError):
    """Raised when a document yields no usable text."""

    default_user_message = "Text could not be extracted from this document."


class OCRUnavailableError(DocumentParsingError):
    """Raised when OCR is required but the Tesseract binary is missing."""

    default_user_message = "OCR is unavailable. Install Tesseract to process scanned documents."


class DocumentLimitError(DocumentParsingError):
    """Raised when a document exceeds a configured resource limit."""

    default_user_message = "This document exceeds the allowed processing limits."


class UnsafePathError(ResumeGuardianError):
    """Raised when a filesystem path is outside the approved directories."""

    default_user_message = "This file location is not allowed."
