"""Custom exception hierarchy so callers can handle failures precisely."""


class ResumeGuardianError(Exception):
    """Base class for every error raised by ResumeGuardian AI."""


class UnsupportedFileTypeError(ResumeGuardianError):
    """Raised when a document's extension is not supported."""


class DocumentParsingError(ResumeGuardianError):
    """Raised when a supported document cannot be read or decoded."""


class EmptyDocumentError(ResumeGuardianError):
    """Raised when a document yields no usable text."""


class OCRUnavailableError(DocumentParsingError):
    """Raised when OCR is required but the Tesseract binary is missing."""
