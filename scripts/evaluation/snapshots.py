"""Extracted-text snapshots: pin the evaluation input of every document.

Annotation spans, hashes and the evaluated text all depend on what the parser
extracts. For PDFs and images that depends on pdfplumber, pdfminer, Pillow,
Tesseract and its language data, as well as on ResumeGuardian's own parser code.
A Tesseract upgrade can silently change the extracted text.

A snapshot ``snapshots/<folder>/<id>.json`` stores, for one document:

* the exact extracted text and its SHA-256;
* the SHA-256 of the document file it came from;
* the extractor environment: Python, the parsing packages, a hash of
  ``src/parser`` and the text utilities, and the Tesseract version (PDF and
  image documents only).

On validation the stored text is the evaluation input. The document is also
re-extracted with the current environment, and a different result is reported
as **extraction drift**, together with what changed in the environment. Drift is
an error unless the caller explicitly chooses ``text_source="snapshot"``, which
evaluates on the pinned text and records the drift as a limitation of the run.

Snapshots are written only by ``scripts/evaluate.py snapshot-text``. They are
never overwritten silently: an update needs a reason, is logged in
``audit.jsonl``, and is refused for documents in a frozen test split.
Snapshots of test documents are part of the frozen test checksum.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
from functools import lru_cache
from pathlib import Path
from typing import Any

from scripts.evaluation.records import file_sha256

SNAPSHOT_DIR = "snapshots"
SNAPSHOT_FORMAT = "1.0"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
#: Application code that determines extracted text (hashed, never modified).
EXTRACTOR_CODE = (PROJECT_ROOT / "src" / "parser", PROJECT_ROOT / "src" / "utils" / "text_utils.py")
PACKAGES = ("pdfplumber", "pdfminer.six", "pypdfium2", "python-docx", "Pillow", "pytesseract")
OCR_SUFFIXES = frozenset({".pdf", ".png", ".jpg", ".jpeg"})


def snapshot_path(root: Path, folder: str, item_id: str) -> Path:
    """Where the snapshot of ``folder/item_id`` lives."""
    return root / SNAPSHOT_DIR / folder / f"{item_id}.json"


def text_sha256(text: str) -> str:
    """Same hash as :func:`scripts.evaluation.dataset.text_sha256`."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def extractor_code_sha256() -> str:
    """Hash of the application's parser code (detects extractor code changes)."""
    digest = hashlib.sha256()
    for base in EXTRACTOR_CODE:
        for path in sorted(base.rglob("*.py")) if base.is_dir() else [base]:
            digest.update(path.relative_to(PROJECT_ROOT).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


@lru_cache(maxsize=1)
def tesseract_version() -> str | None:
    """Version of the Tesseract binary the application would use (None if unavailable)."""
    try:
        import pytesseract

        from src.parser.image_reader import is_tesseract_available

        return str(pytesseract.get_tesseract_version()) if is_tesseract_available() else None
    except Exception:  # noqa: BLE001 - absence is recorded, not fatal
        return None


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def extractor_environment(document: str) -> dict[str, Any]:
    """What produced the text of ``document`` (file name decides whether OCR may be involved)."""
    ocr = Path(document).suffix.lower() in OCR_SUFFIXES
    return {
        "python": platform.python_version(),
        "packages": {name: _package_version(name) for name in PACKAGES},
        "extractor_code_sha256": extractor_code_sha256(),
        "tesseract": tesseract_version() if ocr else "not used",
    }


def environment_differences(recorded: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Human-readable list of environment fields that differ."""
    changes = []
    for key in ("python", "extractor_code_sha256", "tesseract"):
        if recorded.get(key) != current.get(key):
            changes.append(f"{key} {recorded.get(key)} -> {current.get(key)}")
    for name in PACKAGES:
        old, new = (recorded.get("packages") or {}).get(name), (current.get("packages") or {}).get(name)
        if old != new:
            changes.append(f"{name} {old} -> {new}")
    return changes


def make_snapshot(root: Path, folder: str, item_id: str, document: str, text: str, created_on: str) -> dict[str, Any]:
    """A snapshot record (not written)."""
    return {"snapshot_format": SNAPSHOT_FORMAT, "id": item_id, "folder": folder, "document": document,
            "document_sha256": file_sha256(root / folder / document), "text_sha256": text_sha256(text),
            "length": len(text), "created_on": created_on, "extractor": extractor_environment(document), "text": text}


def write_snapshot(path: Path, snapshot: dict[str, Any]) -> None:
    """Write ``snapshot`` to ``path`` (the caller decides whether overwriting is allowed)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def check_snapshot(snapshot: Any, root: Path, folder: str, item_id: str, document: str) -> list[str]:
    """Integrity problems of a loaded snapshot (empty = usable)."""
    keys = ("snapshot_format", "id", "folder", "document", "document_sha256", "text_sha256", "length", "extractor", "text")
    if not isinstance(snapshot, dict) or any(k not in snapshot for k in keys) or not isinstance(snapshot["text"], str):
        return ["snapshot is malformed"]
    problems = []
    if (snapshot["id"], snapshot["folder"], snapshot["document"]) != (item_id, folder, document):
        problems.append("snapshot belongs to a different document")
    if snapshot["document_sha256"] != file_sha256(root / folder / document):
        problems.append("the document file changed after its text was snapshotted (re-snapshot with a reason)")
    if snapshot["text_sha256"] != text_sha256(snapshot["text"]) or snapshot["length"] != len(snapshot["text"]):
        problems.append("snapshot text was edited (its hash does not match)")
    return problems
