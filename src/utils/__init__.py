"""Shared utilities: logging, exceptions, text helpers and report generation."""

from src.utils.exceptions import (
    DocumentLimitError,
    DocumentParsingError,
    EmptyDocumentError,
    ResumeGuardianError,
    UnsafePathError,
    UnsupportedFileTypeError,
)
from src.utils.logger import get_logger

__all__ = [
    "DocumentLimitError",
    "DocumentParsingError",
    "EmptyDocumentError",
    "ResumeGuardianError",
    "UnsafePathError",
    "UnsupportedFileTypeError",
    "get_logger",
]
