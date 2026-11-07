"""Load and validate an evaluation dataset.

Dataset layout (see ``eval/README.md``)::

    <root>/
      manifest.json              # provenance, privacy flag, dev/test split
      resumes/<id>.<ext>          # documents
      resumes/<id>.json           # annotations (eval/schemas/resume.schema.json)
      jobs/<id>.<ext>
      jobs/<id>.json              # (eval/schemas/job.schema.json)
      pairs.json                  # relevance judgements (eval/schemas/pairs.schema.json)

Validation has two layers: JSON Schema for structure, and cross-file checks
for everything a schema cannot express (ids, spans, document hashes, split
separation, the frozen-test checksum and privacy rules).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = PROJECT_ROOT / "eval" / "schemas"
SPLITS = ("dev", "test")


@dataclass
class ValidationReport:
    """Outcome of validating a dataset."""

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """True when there are no errors (warnings are allowed)."""
        return not self.errors


@dataclass
class Dataset:
    """An evaluation dataset loaded from disk."""

    root: Path
    manifest: dict[str, Any]
    resumes: dict[str, dict[str, Any]]
    jobs: dict[str, dict[str, Any]]
    pairs: list[dict[str, Any]]

    def split_ids(self, split: str) -> tuple[list[str], list[str]]:
        """Resume and job ids belonging to ``split``."""
        spec = self.manifest["splits"][split]
        return list(spec["resumes"]), list(spec["jobs"])

    def split_pairs(self, split: str) -> list[dict[str, Any]]:
        """Pairs whose resume and job are both in ``split``."""
        resumes, jobs = map(set, self.split_ids(split))
        return [p for p in self.pairs if p["resume_id"] in resumes and p["job_id"] in jobs]


# --------------------------------------------------------------------------- #
# Schema loading
# --------------------------------------------------------------------------- #
def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def schema_validators() -> dict[str, Draft202012Validator]:
    """Validators for every schema, with cross-schema ``$ref`` resolution."""
    schemas = {p.stem.removesuffix(".schema"): _load_json(p) for p in SCHEMA_DIR.glob("*.schema.json")}
    registry: Registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values())
    return {name: Draft202012Validator(schema, registry=registry) for name, schema in schemas.items()}


def _schema_errors(validator: Draft202012Validator, instance: Any, label: str) -> list[str]:
    return [f"{label}: {'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
            for e in sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path))]


# --------------------------------------------------------------------------- #
# Text extraction and checksums
# --------------------------------------------------------------------------- #
def extract_text(root: Path, folder: str, document: str) -> str:
    """Text of a dataset document exactly as the application extracts it."""
    from src.config import SUPPORTED_JOB_EXTENSIONS
    from src.parser.parser import DocumentParser

    allowed = SUPPORTED_JOB_EXTENSIONS if folder == "jobs" else None
    parser = DocumentParser(allowed_extensions=allowed, allowed_roots=(root,))
    return parser.parse(root / folder / document).text


def text_sha256(text: str) -> str:
    """Hash used to tie annotation spans to a specific extracted text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_split_checksum(dataset: Dataset) -> str:
    """Checksum over every file and pair in the test split (detects any edit)."""
    digest = hashlib.sha256()
    resumes, jobs = dataset.split_ids("test")
    for folder, ids in (("resumes", sorted(resumes)), ("jobs", sorted(jobs))):
        for item_id in ids:
            annotation = dataset.root / folder / f"{item_id}.json"
            digest.update(annotation.name.encode() + b"\0" + annotation.read_bytes())
            document = dataset.root / folder / (dataset.resumes if folder == "resumes" else dataset.jobs)[item_id]["document"]
            digest.update(document.name.encode() + b"\0" + document.read_bytes())
    pairs = sorted(dataset.split_pairs("test"), key=lambda p: (p["resume_id"], p["job_id"]))
    digest.update(json.dumps(pairs, sort_keys=True).encode())
    return digest.hexdigest()


def is_git_ignored(path: Path) -> bool | None:
    """True/False if ``path`` is (not) ignored by git; None if git is unavailable."""
    try:
        result = subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=PROJECT_ROOT,
                                capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode in (0, 1):
        return result.returncode == 0
    return None


# --------------------------------------------------------------------------- #
# Loading + validation
# --------------------------------------------------------------------------- #
def load_dataset(root: Path | str) -> tuple[Dataset | None, ValidationReport]:
    """Load ``root`` and validate it. Returns ``(None, report)`` if unreadable."""
    root = Path(root).resolve()
    report = ValidationReport()
    validators = schema_validators()

    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        report.errors.append(f"missing {manifest_path.name}")
        return None, report
    manifest = _load_json(manifest_path)
    report.errors += _schema_errors(validators["manifest"], manifest, "manifest.json")
    if report.errors:
        return None, report

    dataset = Dataset(root, manifest, {}, {}, [])
    for folder, kind, store in (("resumes", "resume", dataset.resumes), ("jobs", "job", dataset.jobs)):
        ids = {i for split in SPLITS for i in manifest["splits"][split][folder]}
        for item_id in sorted(ids):
            path = root / folder / f"{item_id}.json"
            if not path.is_file():
                report.errors.append(f"{folder}/{item_id}.json: annotation file missing")
                continue
            data = _load_json(path)
            schema_problems = _schema_errors(validators[kind], data, f"{folder}/{item_id}.json")
            report.errors += schema_problems
            if not schema_problems:
                store[item_id] = data

    pairs_path = root / "pairs.json"
    if pairs_path.is_file():
        pairs = _load_json(pairs_path)
        problems = _schema_errors(validators["pairs"], pairs, "pairs.json")
        report.errors += problems
        dataset.pairs = [] if problems else pairs
    else:
        report.warnings.append("pairs.json missing: relevance metrics will be empty")

    _cross_checks(dataset, report)
    return dataset, report


def _cross_checks(dataset: Dataset, report: ValidationReport) -> None:
    """Checks a JSON Schema cannot express."""
    manifest, root = dataset.manifest, dataset.root
    splits = manifest["splits"]

    # Split separation: no document may appear in both splits.
    for folder in ("resumes", "jobs"):
        overlap = set(splits["dev"][folder]) & set(splits["test"][folder])
        if overlap:
            report.errors.append(f"{folder} in both dev and test: {sorted(overlap)}")

    # Privacy.
    if manifest["contains_personal_data"] and manifest["provenance"] != "consented_anonymised":
        report.errors.append("contains_personal_data=true requires provenance 'consented_anonymised'")
    if manifest["provenance"] != "illustrative" or manifest["contains_personal_data"]:
        ignored = is_git_ignored(root / "manifest.json")
        if ignored is False:
            report.errors.append("non-illustrative datasets must live in a git-ignored folder "
                                 "(e.g. eval/data/) so documents cannot be committed by accident")
        elif ignored is None:
            report.warnings.append("could not confirm the dataset folder is git-ignored")

    # Annotation files: ids, documents, provenance consistency, spans and hashes.
    for folder, store in (("resumes", dataset.resumes), ("jobs", dataset.jobs)):
        for item_id, data in store.items():
            label = f"{folder}/{item_id}.json"
            if data["id"] != item_id:
                report.errors.append(f"{label}: id '{data['id']}' does not match file name")
            status = data["annotation"]["status"]
            if (status == "illustrative") != (manifest["provenance"] == "illustrative"):
                report.errors.append(f"{label}: annotation status '{status}' conflicts with "
                                     f"dataset provenance '{manifest['provenance']}'")
            if data["annotation"]["guidelines_version"] != manifest["guidelines_version"]:
                report.warnings.append(f"{label}: annotated with guidelines "
                                       f"{data['annotation']['guidelines_version']}")
            document = root / folder / data["document"]
            if not document.is_file():
                report.errors.append(f"{label}: document '{data['document']}' not found")
                continue
            _check_spans(root, folder, data, label, report)

    # Pairs.
    seen: set[tuple[str, str]] = set()
    for pair in dataset.pairs:
        key = (pair["resume_id"], pair["job_id"])
        if key in seen:
            report.errors.append(f"pairs.json: duplicate pair {key}")
        seen.add(key)
        if pair["resume_id"] not in dataset.resumes or pair["job_id"] not in dataset.jobs:
            report.errors.append(f"pairs.json: unknown resume or job in {key}")
            continue
        in_split = [s for s in SPLITS if pair["resume_id"] in splits[s]["resumes"]
                    and pair["job_id"] in splits[s]["jobs"]]
        if not in_split:
            report.errors.append(f"pairs.json: {key} crosses the dev/test boundary")
        raters = [r["rater"] for r in pair["ratings"]]
        if len(raters) != len(set(raters)):
            report.errors.append(f"pairs.json: {key} has duplicate raters")

    # Frozen test split.
    test = splits["test"]
    if test.get("frozen") and not report.errors:
        actual = test_split_checksum(dataset)
        if test.get("sha256") != actual:
            report.errors.append("test split is frozen but its files changed (checksum mismatch)")


def _check_spans(root: Path, folder: str, data: dict[str, Any], label: str,
                 report: ValidationReport) -> None:
    """Spans must lie in the extracted text and match their surface strings."""
    try:
        text = extract_text(root, folder, data["document"])
    except Exception as exc:  # noqa: BLE001 - reported, not swallowed
        report.warnings.append(f"{label}: text not verifiable ({type(exc).__name__}); "
                               "spans and hash unchecked")
        return
    if text_sha256(text) != data["text_sha256"]:
        report.errors.append(f"{label}: text_sha256 does not match the extracted text "
                             "(document or extractor changed; re-check spans)")
        return
    items = [(s, s["surface"]) for s in data.get("skills", [])]
    items += [(e, None) for e in data.get("education", []) + data.get("roles", []) if "span" in e]
    for item, surface in items:
        start, end = item["span"]
        if not 0 <= start < end <= len(text):
            report.errors.append(f"{label}: span {item['span']} outside text (length {len(text)})")
        elif surface is not None and text[start:end] != surface:
            report.errors.append(f"{label}: span {item['span']} is {text[start:end]!r}, "
                                 f"expected {surface!r}")
