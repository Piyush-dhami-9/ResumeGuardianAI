"""Local, best-effort checks for personal identifiers (no network, no external services).

These checks reduce the chance that personal data enters an evaluation dataset;
they cannot prove a document is anonymous (names, for instance, are not
detectable by pattern). The human anonymisation checklist in
``eval/DATA_POLICY.md`` remains mandatory.

Allowed placeholders:

* e-mail addresses at reserved domains (RFC 2606/6761): ``example.com``,
  ``example.org``, ``example.net`` and any ``.example``, ``.test``, ``.invalid``
  or ``.localhost`` domain;
* fictional telephone numbers in the reserved NANP range 555-0100 to 555-0199.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})")
_RESERVED_DOMAINS = {"example.com", "example.org", "example.net"}
_RESERVED_TLDS = (".example", ".test", ".invalid", ".localhost")
_PHONE = re.compile(r"(?<![\w-])(\+?\(?\d[\d\s().-]{8,}\d)(?![\w-])")
_FICTIONAL_PHONE = re.compile(r"555\D{0,3}01\d\d")
_PROFILE_URL = re.compile(
    r"\b(?:https?://)?(?:www\.)?(linkedin\.com/in|github\.com|gitlab\.com|twitter\.com|x\.com|"
    r"facebook\.com|instagram\.com|medium\.com/@)/?[A-Za-z0-9_.-]+", re.IGNORECASE)
_DATE_OF_BIRTH = re.compile(r"\b(date of birth|d\.?o\.?b\.?|born on)\b", re.IGNORECASE)
_NATIONAL_ID = re.compile(r"\b(\d{3}-\d{2}-\d{4}|\d{4}\s\d{4}\s\d{4})\b")


@dataclass(frozen=True)
class Finding:
    """A suspected personal identifier."""

    kind: str
    excerpt: str  # masked, never the full value

    def describe(self) -> str:
        return f"{self.kind} ({self.excerpt})"


def _mask(value: str) -> str:
    """Show only enough of a match to locate it without repeating it."""
    value = value.strip()
    return value[:3] + "…" if len(value) > 3 else "…"


def scan_text(text: str) -> list[Finding]:
    """Suspected personal identifiers in ``text``."""
    findings: list[Finding] = []
    for match in _EMAIL.finditer(text):
        domain = match.group(1).lower()
        if domain not in _RESERVED_DOMAINS and not domain.endswith(_RESERVED_TLDS):
            findings.append(Finding("e-mail address", _mask(match.group(0))))
    for match in _PHONE.finditer(text):
        value = match.group(1)
        if sum(c.isdigit() for c in value) >= 10 and not _FICTIONAL_PHONE.search(value):
            findings.append(Finding("telephone number", _mask(value)))
    findings += [Finding("profile URL", _mask(m.group(0))) for m in _PROFILE_URL.finditer(text)]
    findings += [Finding("date of birth", m.group(0)) for m in _DATE_OF_BIRTH.finditer(text)]
    findings += [Finding("national ID-like number", _mask(m.group(0))) for m in _NATIONAL_ID.finditer(text)]
    return findings


def free_text_fields(data: Any, path: str = "") -> list[tuple[str, str]]:
    """(json-path, value) of free-text fields that people write: notes, rationale, uncertainty."""
    out: list[tuple[str, str]] = []
    if isinstance(data, dict):
        for key, value in data.items():
            sub = f"{path}/{key}"
            if key in {"notes", "rationale", "uncertainty"} and isinstance(value, str):
                out.append((sub, value))
            else:
                out += free_text_fields(value, sub)
    elif isinstance(data, list):
        for index, value in enumerate(data):
            out += free_text_fields(value, f"{path}/{index}")
    return out


def file_metadata_findings(path: Path) -> tuple[list[str], list[str]]:
    """(errors, warnings) for identifying metadata embedded in a document file."""
    errors: list[str] = []
    warnings: list[str] = []
    suffix = path.suffix.lower()
    try:
        if suffix == ".docx":
            from docx import Document

            doc = Document(str(path))
            props = doc.core_properties
            for name in ("author", "last_modified_by"):
                if (getattr(props, name) or "").strip():
                    errors.append(f"DOCX metadata '{name}' is set (remove it by re-exporting)")
            if doc.inline_shapes:
                warnings.append("DOCX contains images: confirm none is a photograph of a person")
        elif suffix == ".pdf":
            import pdfplumber

            with pdfplumber.open(str(path)) as pdf:
                if str((pdf.metadata or {}).get("Author") or "").strip():
                    errors.append("PDF metadata 'Author' is set (remove it by re-exporting)")
                if any(page.images for page in pdf.pages):
                    warnings.append("PDF contains images: confirm none is a photograph of a person")
        elif suffix in {".png", ".jpg", ".jpeg"}:
            from PIL import Image

            with Image.open(path) as image:
                exif = image.getexif()
                if 34853 in exif:  # GPSInfo
                    errors.append("image EXIF contains GPS location (strip EXIF)")
                elif len(exif):
                    warnings.append("image has EXIF metadata (strip it before use)")
            warnings.append("image document: confirm it contains no photograph of a person")
    except Exception as exc:  # noqa: BLE001 - reported, never fatal
        warnings.append(f"metadata not checked ({type(exc).__name__})")
    return errors, warnings
