"""Universal document parsing package."""

from src.parser.parser import (
    DocumentParser,
    ParsedDocument,
    build_job_parser,
    build_resume_parser,
)

__all__ = ["DocumentParser", "ParsedDocument", "build_job_parser", "build_resume_parser"]
