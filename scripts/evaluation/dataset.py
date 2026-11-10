"""Load and validate an evaluation dataset (schema 1.0 legacy and 2.0).

Schema 1.0 layout (legacy; still supported, see ``eval/README.md``)::

    <root>/manifest.json
    <root>/resumes/<id>.<ext>   <root>/resumes/<id>.json     # one annotation per document
    <root>/jobs/<id>.<ext>      <root>/jobs/<id>.json
    <root>/pairs.json                                         # all raters in one file

Schema 2.0 layout (independent annotation records)::

    <root>/manifest.json                                      # schema_version "2.0", people, requirements
    <root>/resumes/<id>.<ext>   <root>/resumes/<id>.meta.json # provenance, consent, group, reference date
    <root>/jobs/<id>.<ext>      <root>/jobs/<id>.meta.json
    <root>/annotations/<annotator>/{resumes,jobs}/<id>.json   # individual records (immutable once submitted)
    <root>/adjudicated/{resumes,jobs}/<id>.json               # adjudicated reference records
    <root>/pairs.json                                         # pair design only
    <root>/ratings/<rater>.json                               # one file per rater
    <root>/adjudicated/pairs.json                             # adjudicated pair outcomes
    <root>/snapshots/{resumes,jobs}/<id>.json                 # pinned extracted text (optional, both versions)
    <root>/audit.jsonl                                        # hash-chained audit trail

Validation has two layers: JSON Schema for structure, then cross-file checks
for everything a schema cannot express (ids, spans, hashes, annotator counts,
adjudication sources, split separation and duplicates, the frozen test split,
provenance and privacy).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from scripts.evaluation import audit, duplicates, privacy, snapshots, splitting
from scripts.evaluation.records import (
    DURATION_FROM,
    disputed_fields,
    document_views,
    file_sha256,
    guidelines_at_least,
    rating_sha256,
    responsibility_only_problems,
    skill_vocabulary,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = PROJECT_ROOT / "eval" / "schemas"
SPLITS = ("dev", "test")
#: Where evaluation text comes from: "live" (current extractor; drift from a snapshot is an
#: error) or "snapshot" (pinned snapshot text; drift is reported but not fatal).
TEXT_SOURCES = ("live", "snapshot")
FOLDERS = ("resumes", "jobs")
#: Folder -> (v1 schema, v2 schema, v2 role able to annotate it).
KINDS = {"resumes": ("resume", "resume-v2", "resume_annotator"), "jobs": ("job", "job-v2", "job_annotator")}
#: Statuses whose labels count as a reference for metrics.
REFERENCE_STATUSES = {"illustrative", "single", "adjudicated"}
#: Folders holding bundled/example documents that must never appear in a real test split.
CONTAMINATION_SOURCES = (PROJECT_ROOT / "data" / "resumes", PROJECT_ROOT / "data" / "jobs",
                         PROJECT_ROOT / "eval" / "examples", PROJECT_ROOT / "tests")

DocKey = tuple[str, str]  # (folder, id)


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
    """An evaluation dataset, normalised so the harness treats every schema version alike.

    ``resumes`` / ``jobs`` hold the *reference* record of each document that has
    one (an adjudicated record, a single submitted record, or a v1 annotation).
    Their ``annotation`` block carries the derived ``status``. Documents without
    a usable reference are listed in ``excluded`` with the reason.
    """

    root: Path
    manifest: dict[str, Any]
    resumes: dict[str, dict[str, Any]]
    jobs: dict[str, dict[str, Any]]
    pairs: list[dict[str, Any]]
    schema_version: str = "1.0"
    documents: dict[DocKey, str] = field(default_factory=dict)
    meta: dict[DocKey, dict[str, Any]] = field(default_factory=dict)
    statuses: dict[DocKey, str] = field(default_factory=dict)
    excluded: dict[DocKey, str] = field(default_factory=dict)
    individual: dict[DocKey, dict[str, dict[str, Any]]] = field(default_factory=dict)
    texts: dict[DocKey, str] = field(default_factory=dict)
    text_source: str = "live"
    #: Documents whose evaluation text comes from a verified snapshot.
    snapshotted: set[DocKey] = field(default_factory=set)
    #: Documents whose current extraction differs from their snapshot -> environment changes.
    drift: dict[DocKey, list[str]] = field(default_factory=dict)
    #: Duration metadata of each valid, submitted pair rating (D16), {(resume_id, job_id): {rater: {
    #: "guidelines_version", and "duration_minutes" exactly as stored, if present}}}. Kept apart from
    #: ``pairs`` so no metric reads it; used only for the supplementary duration-coverage report.
    rating_metadata: dict[tuple[str, str], dict[str, dict[str, Any]]] = field(default_factory=dict)

    @property
    def is_illustrative(self) -> bool:
        return self.manifest["provenance"] == "illustrative"

    def split_ids(self, split: str) -> tuple[list[str], list[str]]:
        """Resume and job ids belonging to ``split``."""
        spec = self.manifest["splits"][split]
        return list(spec["resumes"]), list(spec["jobs"])

    def split_of(self, folder: str, item_id: str) -> str | None:
        """The split a document belongs to."""
        return next((s for s in SPLITS if item_id in self.manifest["splits"][s][folder]), None)

    def split_pairs(self, split: str) -> list[dict[str, Any]]:
        """Pairs whose resume and job are both in ``split``."""
        resumes, jobs = map(set, self.split_ids(split))
        return [p for p in self.pairs if p["resume_id"] in resumes and p["job_id"] in jobs]

    def reference_date(self, folder: str, item_id: str) -> date:
        """Date a document is evaluated as of ("Present", "expected")."""
        if (folder, item_id) in self.meta:
            return date.fromisoformat(self.meta[(folder, item_id)]["reference_date"])
        store = self.resumes if folder == "resumes" else self.jobs
        return date.fromisoformat(store[item_id]["annotation"]["annotated_on"])


# --------------------------------------------------------------------------- #
# Schemas
# --------------------------------------------------------------------------- #
def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def schema_validators() -> dict[str, Draft202012Validator]:
    """Validators for every schema, with cross-schema ``$ref`` resolution."""
    schemas = {p.name.removesuffix(".schema.json"): _load_json(p) for p in SCHEMA_DIR.glob("*.schema.json")}
    registry: Registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values())
    return {name: Draft202012Validator(schema, registry=registry) for name, schema in schemas.items()}


def _schema_errors(validator: Draft202012Validator, instance: Any, label: str) -> list[str]:
    return [f"{label}: {'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
            for e in sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path))]


def schema_version_of(manifest: Any) -> str:
    """'2.0' for v2 manifests, '1.0' for legacy manifests (no ``schema_version``)."""
    return str(manifest.get("schema_version", "1.0")) if isinstance(manifest, dict) else "1.0"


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
    """Checksum over every file and record in the test split (detects any edit).

    The schema 1.0 algorithm is unchanged, so existing frozen checksums stay valid.
    """
    if dataset.schema_version == "2.0":
        return _test_split_checksum_v2(dataset)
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


def _test_split_checksum_v2(dataset: Dataset) -> str:
    """v2: documents, metadata, every individual and adjudicated record, ratings and pair outcomes."""
    digest = hashlib.sha256()
    root = dataset.root

    def add(path: Path) -> None:
        if path.is_file():
            digest.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")

    resumes, jobs = dataset.split_ids("test")
    for folder, ids in (("resumes", sorted(resumes)), ("jobs", sorted(jobs))):
        for item_id in ids:
            add(root / folder / f"{item_id}.meta.json")
            if (folder, item_id) in dataset.documents:
                add(root / folder / dataset.documents[(folder, item_id)])
            for record in sorted((root / "annotations").glob(f"*/{folder}/{item_id}.json")):
                add(record)
            add(root / "adjudicated" / folder / f"{item_id}.json")
            add(snapshots.snapshot_path(root, folder, item_id))
    keys = {(p["resume_id"], p["job_id"]) for p in dataset.split_pairs("test")}
    design = [p for p in _load_json_or(root / "pairs.json", []) if (p["resume_id"], p["job_id"]) in keys]
    digest.update(json.dumps(sorted(design, key=lambda p: (p["resume_id"], p["job_id"])), sort_keys=True).encode())
    for path in sorted((root / "ratings").glob("*.json")):
        data = _load_json_or(path, {})
        entries = [r for r in data.get("ratings", []) if (r.get("resume_id"), r.get("job_id")) in keys]
        header = {k: data.get(k) for k in ("rater", "status", "guidelines_version", "rated_on")}
        digest.update(json.dumps({"header": header, "ratings": sorted(
            entries, key=lambda r: (r["resume_id"], r["job_id"]))}, sort_keys=True).encode())
    outcomes = [a for a in _load_json_or(root / "adjudicated" / "pairs.json", [])
                if (a.get("resume_id"), a.get("job_id")) in keys]
    digest.update(json.dumps(sorted(outcomes, key=lambda a: (a["resume_id"], a["job_id"])), sort_keys=True).encode())
    return digest.hexdigest()


def dataset_checksum(root: Path) -> str:
    """Checksum over every dataset file except the append-only logs (recorded per run)."""
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        if path.name in (audit.AUDIT_FILE, audit.RUN_LOG_FILE, ".DS_Store") or "__pycache__" in path.parts:
            continue
        digest.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def _load_json_or(path: Path, default: Any) -> Any:
    try:
        return _load_json(path) if path.is_file() else default
    except json.JSONDecodeError:
        return default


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
# Loading
# --------------------------------------------------------------------------- #
def load_dataset(root: Path | str, text_source: str = "live", anchors: tuple[Path, ...] = (),
                 run_logs: tuple[Path, ...] = ()) -> tuple[Dataset | None, ValidationReport]:
    """Load ``root`` and validate it. Returns ``(None, report)`` if unreadable.

    ``text_source="snapshot"`` evaluates on pinned snapshot text even where the
    current extractor now produces something different (see ``snapshots.py``).
    ``anchors`` are audit anchor files (``audit-anchor``) the log must still
    extend; ``run_logs`` are extra ``runs.jsonl`` files to cross-check (the
    default reports folder and every run log the audit trail names are always
    checked).
    """
    if text_source not in TEXT_SOURCES:
        raise ValueError(f"text_source must be one of {TEXT_SOURCES}")
    root = Path(root).resolve()
    report = ValidationReport()
    validators = schema_validators()

    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        report.errors.append(f"missing {manifest_path.name}")
        return None, report
    manifest = _load_json(manifest_path)
    version = schema_version_of(manifest)
    if version not in ("1.0", "2.0"):
        report.errors.append(f"manifest.json: unsupported schema_version {version!r}")
        return None, report
    report.errors += _schema_errors(validators["manifest" if version == "1.0" else "manifest-v2"],
                                    manifest, "manifest.json")
    if report.errors:
        return None, report

    dataset = Dataset(root, manifest, {}, {}, [], schema_version=version, text_source=text_source)
    if version == "1.0":
        _load_v1(dataset, validators, report)
    else:
        _load_v2(dataset, validators, report)
    _common_checks(dataset, report)
    _audit_checks(dataset, anchors, run_logs, report)
    return dataset, report


def _load_v1(dataset: Dataset, validators: dict[str, Draft202012Validator], report: ValidationReport) -> None:
    root, manifest = dataset.root, dataset.manifest
    for folder in FOLDERS:
        kind = KINDS[folder][0]
        store = dataset.resumes if folder == "resumes" else dataset.jobs
        for item_id in sorted({i for split in SPLITS for i in manifest["splits"][split][folder]}):
            path = root / folder / f"{item_id}.json"
            if not path.is_file():
                report.errors.append(f"{folder}/{item_id}.json: annotation file missing")
                continue
            data = _load_json(path)
            problems = _schema_errors(validators[kind], data, f"{folder}/{item_id}.json")
            report.errors += problems
            if problems:
                continue
            store[item_id] = data
            dataset.documents[(folder, item_id)] = data["document"]
            dataset.statuses[(folder, item_id)] = _v1_status(data, f"{folder}/{item_id}.json", report)

    pairs_path = root / "pairs.json"
    if pairs_path.is_file():
        pairs = _load_json(pairs_path)
        problems = _schema_errors(validators["pairs"], pairs, "pairs.json")
        report.errors += problems
        dataset.pairs = [] if problems else pairs
    else:
        report.warnings.append("pairs.json missing: relevance metrics will be empty")

    for folder in FOLDERS:
        store = dataset.resumes if folder == "resumes" else dataset.jobs
        for item_id, data in store.items():
            label = f"{folder}/{item_id}.json"
            if data["id"] != item_id:
                report.errors.append(f"{label}: id '{data['id']}' does not match file name")
            status = data["annotation"]["status"]
            if (status == "illustrative") != dataset.is_illustrative:
                report.errors.append(f"{label}: annotation status '{status}' conflicts with "
                                     f"dataset provenance '{manifest['provenance']}'")
            if data["annotation"]["guidelines_version"] != manifest["guidelines_version"]:
                report.warnings.append(f"{label}: annotated with guidelines "
                                       f"{data['annotation']['guidelines_version']}")
            if not dataset.is_illustrative and any(r.get("organization") for r in data.get("roles", [])):
                report.warnings.append(f"{label}: 'organization' may hold real employer names; schema 2.0 "
                                       "records only placeholder labels (organization_label)")
            if not (root / folder / data["document"]).is_file():
                report.errors.append(f"{label}: document '{data['document']}' not found")
                del dataset.documents[(folder, item_id)]
                continue
            text = _document_text(dataset, folder, item_id, report)
            if text is not None:
                _check_record_text(data, text, label, report)
            _check_free_text(data, label, dataset, report)

    for pair in dataset.pairs:
        key = (pair["resume_id"], pair["job_id"])
        raters = [r["rater"] for r in pair["ratings"]]
        if len(raters) != len(set(raters)):
            report.errors.append(f"pairs.json: {key} has duplicate raters")
        if pair["adjudicated"] is not None and len(set(raters)) < 2:
            report.errors.append(f"pairs.json: {key} is adjudicated but has {len(set(raters))} "
                                 "independent rating(s); adjudication needs at least 2")
        if not raters:
            report.warnings.append(f"pairs.json: {key} has no ratings")
        _check_free_text(pair, f"pairs.json {key}", dataset, report)


def _v1_status(data: dict[str, Any], label: str, report: ValidationReport) -> str:
    """Claimed v1 status, downgraded (with an error) when the annotator count cannot support it."""
    status = data["annotation"]["status"]
    annotators = data["annotation"]["annotators"]
    if status in ("double", "adjudicated") and len(annotators) < 2:
        report.errors.append(f"{label}: status '{status}' requires at least 2 independent annotators, "
                             f"but {len(annotators)} listed")
        return "single" if annotators else "draft"
    if status == "single" and len(annotators) != 1:
        report.warnings.append(f"{label}: status 'single' with {len(annotators)} annotators listed")
    return status


# --------------------------------------------------------------------------- #
# Schema 2.0
# --------------------------------------------------------------------------- #
def _load_v2(dataset: Dataset, validators: dict[str, Draft202012Validator], report: ValidationReport) -> None:
    root, manifest = dataset.root, dataset.manifest
    people: dict[str, set[str]] = {}
    for person in manifest["people"]:
        if person["id"] in people:
            report.errors.append(f"manifest.json: person id '{person['id']}' listed twice")
        people[person["id"]] = set(person["roles"])
    accepted = set(manifest.get("accepted_guidelines_versions") or []) | {manifest["guidelines_version"]}
    requirements = manifest["requirements"]

    def check_person(person_id: str, role: str, label: str) -> None:
        if person_id not in people:
            report.errors.append(f"{label}: '{person_id}' is not registered in manifest.json people")
        elif role not in people[person_id]:
            report.errors.append(f"{label}: '{person_id}' does not have the role '{role}'")

    def check_version(version: str, label: str) -> None:
        if version not in accepted:
            report.errors.append(f"{label}: guidelines version {version} is not accepted by this dataset "
                                 f"({', '.join(sorted(accepted))})")

    def check_status(status: str, label: str) -> None:
        if (status == "illustrative") != dataset.is_illustrative:
            report.errors.append(f"{label}: status '{status}' conflicts with dataset provenance "
                                 f"'{manifest['provenance']}'")

    for folder in FOLDERS:
        _, schema, role = KINDS[folder]
        store = dataset.resumes if folder == "resumes" else dataset.jobs
        for item_id in sorted({i for split in SPLITS for i in manifest["splits"][split][folder]}):
            key = (folder, item_id)
            meta = _load_meta(dataset, validators, folder, item_id, report)
            if meta is None:
                continue
            if (root / folder / f"{item_id}.json").exists():
                report.errors.append(f"{folder}/{item_id}.json: schema 2.0 keeps annotations under "
                                     "annotations/ and adjudicated/, not next to the document")
            text = _document_text(dataset, folder, item_id, report)

            individual: dict[str, dict[str, Any]] = {}
            for path in sorted((root / "annotations").glob(f"*/{folder}/{item_id}.json")):
                label = path.relative_to(root).as_posix()
                data = _load_json(path)
                problems = _schema_errors(validators[schema], data, label)
                report.errors += problems
                if problems:
                    continue
                record = data["record"]
                if record["kind"] != "individual":
                    report.errors.append(f"{label}: only individual records belong under annotations/")
                    continue
                if record["annotator"] != path.parts[-3]:
                    report.errors.append(f"{label}: annotator '{record['annotator']}' does not match "
                                         f"folder '{path.parts[-3]}'")
                    continue
                check_person(record["annotator"], role, label)
                check_version(record["guidelines_version"], label)
                check_status(record["status"], label)
                _check_identity(data, meta, item_id, label, report)
                if text is not None:
                    _check_record_text(data, text, label, report)
                _check_free_text(data, label, dataset, report)
                _check_v21_record(data, folder, label, report)
                if record["status"] == "draft":
                    report.warnings.append(f"{label}: draft (not used as a reference or for agreement)")
                    continue
                individual[record["annotator"]] = {**data, "_sha256": file_sha256(path)}
            dataset.individual[key] = individual

            adjudicated = _load_adjudicated(dataset, validators, folder, item_id, schema, meta, text,
                                            individual, check_person, check_version, check_status, report)
            reference, status = _derive_reference(individual, adjudicated, dataset.is_illustrative)
            dataset.statuses[key] = status
            needed = requirements["resume_annotators" if folder == "resumes" else "job_annotators"]
            if len(individual) < needed:
                report.warnings.append(f"{folder}/{item_id}: {len(individual)} of {needed} required "
                                       "independent annotations submitted")
            if reference is None:
                dataset.excluded[key] = ("awaiting adjudication" if status == "double"
                                         else "no submitted annotation")
                continue
            annotators = (sorted(individual) if reference["record"]["kind"] == "individual"
                          else [s["annotator"] for s in reference["record"]["sources"]])
            store[item_id] = {**{k: v for k, v in reference.items() if k != "_sha256"}, "annotation": {
                "status": status, "annotators": annotators,
                "guidelines_version": reference["record"]["guidelines_version"],
                "annotated_on": meta["reference_date"], "reference_date": meta["reference_date"]}}

    _load_v2_pairs(dataset, validators, check_person, check_version, check_status, report)


def _load_meta(dataset: Dataset, validators: dict[str, Draft202012Validator], folder: str, item_id: str,
               report: ValidationReport) -> dict[str, Any] | None:
    path = dataset.root / folder / f"{item_id}.meta.json"
    label = f"{folder}/{item_id}.meta.json"
    if not path.is_file():
        report.errors.append(f"{label}: document metadata missing")
        return None
    meta = _load_json(path)
    problems = _schema_errors(validators["document-v2"], meta, label)
    report.errors += problems
    if problems:
        return None
    if meta["id"] != item_id:
        report.errors.append(f"{label}: id '{meta['id']}' does not match file name")
    if meta["kind"] != folder[:-1]:
        report.errors.append(f"{label}: kind '{meta['kind']}' does not belong in {folder}/")
    if not (dataset.root / folder / meta["document"]).is_file():
        report.errors.append(f"{label}: document '{meta['document']}' not found")
        return None
    if folder == "jobs" and Path(meta["document"]).suffix.lower() not in (".pdf", ".docx", ".txt"):
        report.errors.append(f"{label}: job descriptions must be PDF, DOCX or TXT")
    _check_provenance(meta, dataset, label, report)
    dataset.meta[(folder, item_id)] = meta
    dataset.documents[(folder, item_id)] = meta["document"]
    return meta


def _check_provenance(meta: dict[str, Any], dataset: Dataset, label: str, report: ValidationReport) -> None:
    """Per-document provenance, consent, anonymisation and retention rules."""
    provenance, manifest_provenance = meta["provenance"], dataset.manifest["provenance"]
    if (provenance == "illustrative") != (manifest_provenance == "illustrative"):
        report.errors.append(f"{label}: provenance '{provenance}' conflicts with dataset provenance "
                             f"'{manifest_provenance}'")
    elif manifest_provenance not in ("mixed", "illustrative") and provenance != manifest_provenance:
        report.errors.append(f"{label}: provenance '{provenance}' differs from dataset provenance "
                             f"'{manifest_provenance}' (use 'mixed' for mixed sources)")
    anonymisation = meta["anonymisation"]
    if anonymisation["status"] == "pending":
        report.errors.append(f"{label}: anonymisation is pending; the document may not be used yet")
    if provenance == "consented_anonymised":
        if not meta.get("consent_id"):
            report.errors.append(f"{label}: consented_anonymised documents need a consent_id")
        if anonymisation["status"] != "completed":
            report.errors.append(f"{label}: consented_anonymised documents must have completed anonymisation")
        elif not anonymisation.get("checklist_version") or not anonymisation.get("completed_on"):
            report.errors.append(f"{label}: record the anonymisation checklist version and date")
        if not (meta.get("retention") or {}).get("delete_after"):
            report.errors.append(f"{label}: consented documents need retention.delete_after")
    elif meta.get("consent_id"):
        report.warnings.append(f"{label}: consent_id set on a '{provenance}' document")
    if provenance == "public_licensed" and not meta.get("licence"):
        report.errors.append(f"{label}: public_licensed documents need a licence")
    if meta["contains_personal_data"] and provenance != "consented_anonymised":
        report.errors.append(f"{label}: contains_personal_data=true requires provenance 'consented_anonymised'")
    delete_after = (meta.get("retention") or {}).get("delete_after")
    if delete_after and date.fromisoformat(delete_after) < date.today():
        report.errors.append(f"{label}: retention period ended on {delete_after}; delete the document and "
                             "its records (eval/DATA_POLICY.md)")
    if meta["author_role"] == "developer" and provenance == "synthetic":
        report.warnings.append(f"{label}: written by the rule developer (reported as a limitation)")


def _check_identity(data: dict[str, Any], meta: dict[str, Any], item_id: str, label: str,
                    report: ValidationReport) -> None:
    if data["id"] != item_id:
        report.errors.append(f"{label}: id '{data['id']}' does not match '{item_id}'")
    if data["document"] != meta["document"]:
        report.errors.append(f"{label}: document '{data['document']}' differs from metadata '{meta['document']}'")


def _load_adjudicated(dataset: Dataset, validators: dict[str, Draft202012Validator], folder: str,
                      item_id: str, schema: str, meta: dict[str, Any], text: str | None,
                      individual: dict[str, dict[str, Any]], check_person: Any, check_version: Any,
                      check_status: Any, report: ValidationReport) -> dict[str, Any] | None:
    path = dataset.root / "adjudicated" / folder / f"{item_id}.json"
    if not path.is_file():
        return None
    label = path.relative_to(dataset.root).as_posix()
    data = _load_json(path)
    problems = _schema_errors(validators[schema], data, label)
    report.errors += problems
    if problems:
        return None
    record = data["record"]
    if record["kind"] != "adjudicated":
        report.errors.append(f"{label}: records under adjudicated/ must have kind 'adjudicated'")
        return None
    check_person(record["adjudicator"], "adjudicator", label)
    check_version(record["guidelines_version"], label)
    check_status(record["status"], label)
    _check_identity(data, meta, item_id, label, report)
    if text is not None:
        _check_record_text(data, text, label, report)
    _check_free_text(data, label, dataset, report)
    _check_v21_record(data, folder, label, report)
    ok = True
    sources = [s["annotator"] for s in record["sources"]]
    if len(set(sources)) != len(sources):
        report.errors.append(f"{label}: an annotator is listed twice in sources")
        ok = False
    for source in record["sources"]:
        original = individual.get(source["annotator"])
        if original is None:
            report.errors.append(f"{label}: source '{source['annotator']}' has no submitted individual record")
            ok = False
        elif original["_sha256"] != source["sha256"]:
            report.errors.append(f"{label}: individual record of '{source['annotator']}' changed after "
                                 "adjudication (originals are immutable)")
            ok = False
    if record["adjudicator"] in sources:
        report.warnings.append(f"{label}: the adjudicator also annotated this document")
    for missing in sorted(set(individual) - set(sources)):
        report.warnings.append(f"{label}: submitted record of '{missing}' is not among the adjudicated sources")
    for index, decision in enumerate(record["decisions"]):
        unknown = set(decision["values"]) - set(sources)
        if unknown:
            report.errors.append(f"{label}: decision {index} cites non-source annotators {sorted(unknown)}")
        span = decision.get("evidence_span")
        if span and text is not None and not 0 <= span[0] < span[1] <= len(text):
            report.errors.append(f"{label}: decision {index} evidence span {span} outside text")
    if ok:
        ok = _check_disagreements_recorded(dataset, folder, item_id, data, individual, label, report)
    return data if ok else None


def _check_v21_record(data: dict[str, Any], folder: str, label: str, report: ValidationReport) -> None:
    """Guidelines 2.1 rules: responsibility tags (D7f).

    ``duration_minutes`` (D16) is optional under every guidelines version (owner direction,
    2026-11-10): a missing or null duration never invalidates a record. The schema still rejects
    an invalid value such as 0.
    """
    if folder == "jobs":
        report.errors += [f"{label}: {problem}" for problem in responsibility_only_problems(data["skills"])]


def _check_disagreements_recorded(dataset: Dataset, folder: str, item_id: str, data: dict[str, Any],
                                  individual: dict[str, dict[str, Any]], label: str, report: ValidationReport) -> bool:
    """Every disagreement between the sources is resolved in ``decisions``; under 2.1 it was logged first (D19)."""
    record = data["record"]
    sources = {s["annotator"]: s["sha256"] for s in record["sources"]}
    disputed = disputed_fields({a: document_views(folder, individual[a]) for a in sources})
    missing = sorted(set(disputed) - {d["field"] for d in record["decisions"]})
    if missing:
        report.errors.append(f"{label}: disagreements between the source records are not resolved in "
                             f"record.decisions: {', '.join(missing)}")
        return False
    if dataset.is_illustrative or not guidelines_at_least(record["guidelines_version"], DURATION_FROM):
        return True
    logged = [e for e in audit.read(dataset.root / audit.AUDIT_FILE)
              if e.get("action") == "record_disagreements" and e.get("kind") == folder and e.get("id") == item_id
              and {s["annotator"]: s["sha256"] for s in e.get("sources", [])} == sources]
    if not logged:
        report.errors.append(f"{label}: no disagreement list was recorded before adjudication for these source "
                             "records (run adjudication-template first; D19)")
        return False
    if set(disputed) - set(logged[-1].get("fields", [])):
        report.errors.append(f"{label}: the recorded disagreement list does not match the source records")
        return False
    return True


def _derive_reference(individual: dict[str, dict[str, Any]], adjudicated: dict[str, Any] | None,
                      illustrative: bool) -> tuple[dict[str, Any] | None, str]:
    """(reference record, derived status). Status is computed, never self-declared."""
    if adjudicated is not None:
        return adjudicated, "illustrative" if illustrative else "adjudicated"
    if len(individual) >= 2:
        return None, "double"
    if len(individual) == 1:
        return next(iter(individual.values())), "illustrative" if illustrative else "single"
    return None, "draft"


def _load_v2_pairs(dataset: Dataset, validators: dict[str, Draft202012Validator], check_person: Any,
                   check_version: Any, check_status: Any, report: ValidationReport) -> None:
    root = dataset.root
    design_path = root / "pairs.json"
    design: list[dict[str, Any]] = []
    if design_path.is_file():
        design = _load_json(design_path)
        problems = _schema_errors(validators["pairs-v2"], design, "pairs.json")
        report.errors += problems
        if problems:
            design = []
    else:
        report.warnings.append("pairs.json missing: relevance metrics will be empty")
    keys = {(p["resume_id"], p["job_id"]) for p in design}

    ratings: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    for path in sorted((root / "ratings").glob("*.json")):
        label = path.relative_to(root).as_posix()
        data = _load_json(path)
        problems = _schema_errors(validators["ratings-v2"], data, label)
        report.errors += problems
        if problems:
            continue
        rater = data["rater"]
        if rater != path.stem:
            report.errors.append(f"{label}: rater '{rater}' does not match file name")
            continue
        check_person(rater, "pair_rater", label)
        check_version(data["guidelines_version"], label)
        check_status(data["status"], label)
        _check_free_text(data, label, dataset, report)
        seen: set[tuple[str, str]] = set()
        for rating in data["ratings"]:
            key = (rating["resume_id"], rating["job_id"])
            if key in seen:
                report.errors.append(f"{label}: {key} rated twice")
                continue
            seen.add(key)
            if key not in keys:
                report.errors.append(f"{label}: {key} is not in the pair design (pairs.json)")
                continue
            _check_rating_evidence(dataset, rating, f"{label} {key}", report)
            if data["status"] != "draft":
                ratings.setdefault(key, {})[rater] = rating
                dataset.rating_metadata.setdefault(key, {})[rater] = {
                    "guidelines_version": data["guidelines_version"],
                    **({"duration_minutes": rating["duration_minutes"]} if "duration_minutes" in rating else {})}
        if data["status"] == "draft":
            report.warnings.append(f"{label}: draft ratings are not used")

    outcomes: dict[tuple[str, str], dict[str, Any]] = {}
    outcome_path = root / "adjudicated" / "pairs.json"
    if outcome_path.is_file():
        label = "adjudicated/pairs.json"
        data = _load_json(outcome_path)
        problems = _schema_errors(validators["pair-adjudications-v2"], data, label)
        report.errors += problems
        for outcome in [] if problems else data:
            key = (outcome["resume_id"], outcome["job_id"])
            where = f"{label} {key}"
            if key in outcomes:
                report.errors.append(f"{where}: adjudicated twice")
                continue
            if key not in keys:
                report.errors.append(f"{where}: not in the pair design")
                continue
            check_person(outcome["adjudicator"], "adjudicator", where)
            check_version(outcome["guidelines_version"], where)
            check_status(outcome["status"], where)
            if _check_pair_outcome(outcome, ratings.get(key, {}), where, report):
                outcomes[key] = outcome
        _check_free_text(data, label, dataset, report)

    needed = dataset.manifest["requirements"]["pair_raters"]
    for pair in design:
        key = (pair["resume_id"], pair["job_id"])
        rated = ratings.get(key, {})
        if len(rated) < needed:
            report.warnings.append(f"pairs.json: {key} has {len(rated)} of {needed} required ratings")
        outcome = outcomes.get(key)
        dataset.pairs.append({
            "resume_id": key[0], "job_id": key[1], "design_role": pair.get("design_role"),
            "ratings": [{"rater": rater, "score": r["overall"],
                         **{k: r[k] for k in ("skill_alignment", "education_alignment", "experience_alignment",
                                              "confidence")}}
                        for rater, r in sorted(rated.items())],
            "adjudicated": outcome["overall"] if outcome else None,
            "adjudication": outcome,
        })


def _check_pair_outcome(outcome: dict[str, Any], rated: dict[str, dict[str, Any]], where: str,
                        report: ValidationReport) -> bool:
    """Adjudication must cite ≥2 unchanged ratings and follow the disagreement rules."""
    ok = True
    sources = [s["rater"] for s in outcome["sources"]]
    if len(set(sources)) != len(sources):
        report.errors.append(f"{where}: a rater is listed twice in sources")
        return False
    for source in outcome["sources"]:
        rating = rated.get(source["rater"])
        if rating is None:
            report.errors.append(f"{where}: source '{source['rater']}' has no submitted rating for this pair")
            ok = False
        elif rating_sha256(source["rater"], rating) != source["sha256"]:
            report.errors.append(f"{where}: rating of '{source['rater']}' changed after adjudication")
            ok = False
    if not ok:
        return False
    for missing in sorted(set(rated) - set(sources)):
        report.warnings.append(f"{where}: rating of '{missing}' is not among the adjudicated sources")
    scores = [rated[s]["overall"] for s in sources]
    spread = max(scores) - min(scores)
    expected = "unanimous" if spread == 0 else "adjudicator_choice" if spread == 1 else "discussion"
    if outcome["method"] != expected:
        report.errors.append(f"{where}: ratings {scores} require method '{expected}', not '{outcome['method']}'")
        ok = False
    if spread == 0 and outcome["overall"] != scores[0]:
        report.errors.append(f"{where}: unanimous ratings of {scores[0]} cannot be adjudicated to {outcome['overall']}")
        ok = False
    if spread == 1 and outcome["overall"] not in scores:
        report.errors.append(f"{where}: a 1-point disagreement must be resolved to one of {sorted(set(scores))}")
        ok = False
    return ok


def _check_rating_evidence(dataset: Dataset, rating: dict[str, Any], where: str, report: ValidationReport) -> None:
    for index, evidence in enumerate(rating.get("evidence", [])):
        folder, item_id = ("resumes", rating["resume_id"]) if evidence["document"] == "resume" \
            else ("jobs", rating["job_id"])
        text = dataset.texts.get((folder, item_id))
        if text is None:
            continue
        start, end = evidence["span"]
        if not 0 <= start < end <= len(text):
            report.errors.append(f"{where}: evidence {index} span {evidence['span']} outside text")
        elif text[start:end] != evidence["quote"]:
            report.errors.append(f"{where}: evidence {index} span {evidence['span']} is {text[start:end]!r}, "
                                 f"expected {evidence['quote']!r}")


# --------------------------------------------------------------------------- #
# Checks shared by every schema version
# --------------------------------------------------------------------------- #
def _document_text(dataset: Dataset, folder: str, item_id: str, report: ValidationReport) -> str | None:
    """Evaluation text (cached): the verified snapshot if there is one, else the live extraction.

    The live extraction is always attempted, so a changed extractor is reported
    as drift instead of silently changing the input. The text and the file are
    scanned for personal identifiers.
    """
    key = (folder, item_id)
    if key in dataset.texts:
        return dataset.texts[key]
    document = dataset.documents[key]
    label = f"{folder}/{document}"
    snapshot = _load_snapshot(dataset, folder, item_id, document, report)
    try:
        live: str | None = extract_text(dataset.root, folder, document)
    except Exception as exc:  # noqa: BLE001 - reported, not swallowed
        live = None
        if snapshot is None:
            report.warnings.append(f"{label}: text not verifiable ({type(exc).__name__}); spans, hash, "
                                   "duplicates and personal-identifier scan unchecked")
            return None
        report.warnings.append(f"{label}: could not re-extract ({type(exc).__name__}); using the snapshot "
                               "text, extraction drift unchecked")
    if snapshot is not None:
        dataset.snapshotted.add(key)
        if live is not None and live != snapshot["text"]:
            changes = snapshots.environment_differences(snapshot["extractor"],
                                                        snapshots.extractor_environment(document))
            dataset.drift[key] = changes
            message = (f"{label}: extraction drift: the current extractor gives different text from the snapshot "
                       f"({'; '.join(changes) or 'no recorded environment change'})")
            if dataset.text_source == "snapshot":
                report.warnings.append(message + "; evaluating on the snapshot text as requested")
            else:
                report.errors.append(message + "; restore the recorded extractor, evaluate with --text-source "
                                     "snapshot, or re-snapshot (snapshot-text --update) and re-check spans")
        text = str(snapshot["text"])
    else:
        assert live is not None
        text = live
    dataset.texts[key] = text
    for finding in privacy.scan_text(text):
        report.errors.append(f"{label}: possible personal identifier: {finding.describe()} "
                             "(use reserved placeholders, see eval/DATA_POLICY.md)")
    errors, warnings = privacy.file_metadata_findings(dataset.root / folder / document)
    report.errors += [f"{label}: {e}" for e in errors]
    if not dataset.is_illustrative:
        report.warnings += [f"{label}: {w}" for w in warnings]
    return text


def _load_snapshot(dataset: Dataset, folder: str, item_id: str, document: str,
                   report: ValidationReport) -> dict[str, Any] | None:
    path = snapshots.snapshot_path(dataset.root, folder, item_id)
    if not path.is_file():
        return None
    label = path.relative_to(dataset.root).as_posix()
    try:
        data = _load_json(path)
    except json.JSONDecodeError:
        data = None
    problems = snapshots.check_snapshot(data, dataset.root, folder, item_id, document)
    report.errors += [f"{label}: {problem}" for problem in problems]
    return None if problems else data


def _check_record_text(data: dict[str, Any], text: str, label: str, report: ValidationReport) -> None:
    """Spans must lie in the extracted text and match their surface strings."""
    if text_sha256(text) != data["text_sha256"]:
        report.errors.append(f"{label}: text_sha256 does not match the extracted text "
                             "(document or extractor changed; re-check spans)")
        return
    items: list[tuple[dict[str, Any], str | None]] = [(s, s["surface"]) for s in data.get("skills", [])]
    items += [(e, None) for e in data.get("education", []) + data.get("roles", []) if "span" in e]
    items += [({"span": data[k]}, None) for k in ("stated_years_span", "min_years_span") if k in data]
    for item, surface in items:
        start, end = item["span"]
        if not 0 <= start < end <= len(text):
            report.errors.append(f"{label}: span {item['span']} outside text (length {len(text)})")
        elif surface is not None and text[start:end] != surface:
            report.errors.append(f"{label}: span {item['span']} is {text[start:end]!r}, "
                                 f"expected {surface!r}")
    vocabulary = skill_vocabulary()
    for mention in data.get("skills", []):
        name = mention["skill"]
        canonical = vocabulary.canonical_for(name)
        if name not in vocabulary.names and canonical is not None:
            report.warnings.append(f"{label}: skill '{name}' is an alias or variant of database skill "
                                   f"'{canonical}'; use the canonical name")


def _check_free_text(data: Any, label: str, dataset: Dataset, report: ValidationReport) -> None:
    for path, value in privacy.free_text_fields(data):
        for finding in privacy.scan_text(value):
            report.errors.append(f"{label}{path}: possible personal identifier: {finding.describe()}")


def _common_checks(dataset: Dataset, report: ValidationReport) -> None:
    manifest, root = dataset.manifest, dataset.root
    splits = manifest["splits"]

    # Split separation: no document id may appear in both splits.
    for folder in FOLDERS:
        overlap = set(splits["dev"][folder]) & set(splits["test"][folder])
        if overlap:
            report.errors.append(f"{folder} in both dev and test: {sorted(overlap)}")

    # Privacy: dataset location and declared personal data.
    if manifest["contains_personal_data"] and manifest["provenance"] not in ("consented_anonymised", "mixed"):
        report.errors.append("contains_personal_data=true requires provenance 'consented_anonymised'")
    if not dataset.is_illustrative or manifest["contains_personal_data"]:
        ignored = is_git_ignored(root / "manifest.json")
        if ignored is False:
            report.errors.append("non-illustrative datasets must live in a git-ignored folder "
                                 "(e.g. eval/data/) so documents cannot be committed by accident")
        elif ignored is None:
            report.warnings.append("could not confirm the dataset folder is git-ignored")

    # Pairs: duplicates, unknown documents, split boundary.
    seen: set[tuple[str, str]] = set()
    for pair in dataset.pairs:
        key = (pair["resume_id"], pair["job_id"])
        if key in seen:
            report.errors.append(f"pairs.json: duplicate pair {key}")
        seen.add(key)
        if ("resumes", key[0]) not in dataset.documents or ("jobs", key[1]) not in dataset.documents:
            report.errors.append(f"pairs.json: unknown resume or job in {key}")
            continue
        if not [s for s in SPLITS if key[0] in splits[s]["resumes"] and key[1] in splits[s]["jobs"]]:
            report.errors.append(f"pairs.json: {key} crosses the dev/test boundary")

    _duplicate_checks(dataset, report)
    _group_checks(dataset, report)
    _snapshot_checks(dataset, report)
    _freeze_checks(dataset, report)


def _duplicate_checks(dataset: Dataset, report: ValidationReport) -> None:
    """Identical or near-identical documents under different ids (audit finding H2)."""
    for folder in FOLDERS:
        texts = {(split, item_id): dataset.texts[(folder, item_id)]
                 for split in SPLITS for item_id in dataset.manifest["splits"][split][folder]
                 if (folder, item_id) in dataset.texts}
        for duplicate in duplicates.find_duplicates(folder, texts):
            if duplicate.crosses_splits and duplicate.level != "near":
                report.errors.append(f"{duplicate.describe()}: the same document cannot be in both splits")
            elif duplicate.crosses_splits:
                report.warnings.append(f"{duplicate.describe()}: review for leakage; if they share a template "
                                       "or source, give them the same group and split")
            else:
                report.warnings.append(f"{duplicate.describe()} within one split: it is counted twice")

    if dataset.is_illustrative:
        return
    known: dict[str, str] = {}
    for source in CONTAMINATION_SOURCES:
        for path in source.rglob("*") if source.is_dir() else []:
            if path.is_file() and path.suffix.lower() in (".txt", ".pdf", ".docx", ".png", ".jpg", ".jpeg"):
                known.setdefault(file_sha256(path), path.relative_to(PROJECT_ROOT).as_posix())
    for folder in FOLDERS:
        for item_id in dataset.manifest["splits"]["test"][folder]:
            document = dataset.documents.get((folder, item_id))
            if document and (found := known.get(file_sha256(dataset.root / folder / document))):
                report.errors.append(f"{folder}: test document '{item_id}' is identical to {found}, which "
                                     "developers have seen; it cannot be held-out test data")


def _snapshot_checks(dataset: Dataset, report: ValidationReport) -> None:
    """Coverage of text snapshots, orphaned snapshots, and documents outside every split."""
    listed = set(dataset.documents)
    for path in sorted((dataset.root / snapshots.SNAPSHOT_DIR).glob("*/*.json")):
        if (path.parent.name, path.stem) not in listed:
            report.warnings.append(f"{path.relative_to(dataset.root).as_posix()}: snapshot of a document "
                                   "that is not in any split")
    if dataset.schema_version != "2.0":
        return
    missing = sorted(k for k in listed if k not in dataset.snapshotted and k in dataset.texts)
    test = dataset.manifest["splits"]["test"]
    frozen_missing = [f"{f}/{i}" for f, i in missing if dataset.split_of(f, i) == "test" and test.get("frozen")]
    if frozen_missing:
        report.warnings.append(f"frozen test documents without a text snapshot: {frozen_missing}; extraction "
                               "changes are caught by text_sha256 but cannot be diagnosed or worked around")
    elif missing and not dataset.is_illustrative:
        report.warnings.append(f"{len(missing)} document(s) have no text snapshot (run snapshot-text before "
                               "annotating; freeze-test requires snapshots of every test document)")
    for folder in FOLDERS:
        for path in sorted((dataset.root / folder).glob("*.meta.json")):
            item_id = path.name.removesuffix(".meta.json")
            if (folder, item_id) not in listed:
                report.warnings.append(f"{folder}/{path.name}: document is not in any split (assign-splits)")
            elif dataset.meta.get((folder, item_id), {}).get("dev_only") and dataset.split_of(folder, item_id) == "test":
                report.errors.append(f"{folder}/{item_id}: marked dev_only (pilot or developer-seen) but in test")
    errors, warnings = splitting.check_recorded_assignment(dataset.root, dataset.manifest)
    report.errors += errors
    report.warnings += warnings


def _group_checks(dataset: Dataset, report: ValidationReport) -> None:
    """A document group (same person, template or posting) never spans dev and test."""
    groups: dict[str, set[str]] = {}
    for (folder, item_id), meta in dataset.meta.items():
        split = dataset.split_of(folder, item_id)
        if split:
            groups.setdefault(f"{folder}:{meta['group_id']}", set()).add(split)
    for group, found in sorted(groups.items()):
        if len(found) > 1:
            report.errors.append(f"group '{group}' has documents in both dev and test")


def _freeze_checks(dataset: Dataset, report: ValidationReport) -> None:
    """The frozen test split must match its checksum and the audit trail."""
    test = dataset.manifest["splits"]["test"]
    log_path = dataset.root / audit.AUDIT_FILE
    try:
        key = audit.load_key()
    except (audit.AuditError, OSError) as exc:
        report.errors.append(f"audit key: {exc}")
        key = None
    errors, warnings = audit.verify_report(log_path, key)
    report.errors += errors
    report.warnings += warnings
    if errors:
        return
    event = audit.last_freeze_event(audit.read(log_path)) if log_path.is_file() else None
    if test.get("frozen"):
        if not report.errors and test.get("sha256") != test_split_checksum(dataset):
            report.errors.append("test split is frozen but its files changed (checksum mismatch)")
        if event is None:
            if dataset.schema_version == "2.0":
                report.errors.append("test split is frozen but the freeze is not recorded in audit.jsonl "
                                     "(freeze only with scripts/evaluate.py freeze-test)")
            elif not dataset.is_illustrative:
                report.warnings.append("legacy dataset: test freeze not recorded in audit.jsonl")
        elif event["action"] != audit.FREEZE or event.get("sha256") != test.get("sha256"):
            report.errors.append("frozen test checksum differs from the last freeze recorded in audit.jsonl "
                                 "(re-frozen outside the CLI?)")
    elif event is not None and event["action"] == audit.FREEZE:
        report.errors.append("test split was unfrozen without a recorded reset "
                             "(use scripts/evaluate.py reset-test-freeze)")


def _audit_checks(dataset: Dataset, anchors: tuple[Path, ...], run_logs: tuple[Path, ...],
                  report: ValidationReport) -> None:
    """Detect truncation or rewriting of the audit trail and of the run logs that reference it."""
    log_path = dataset.root / audit.AUDIT_FILE
    if any("chain broken" in e or "modified after" in e or "unreadable" in e for e in report.errors):
        return
    default = PROJECT_ROOT / "eval" / "reports" / dataset.manifest["name"] / audit.RUN_LOG_FILE
    errors, warnings = audit.cross_check(log_path, dataset.manifest["name"], (default, *run_logs))
    report.errors += errors
    report.warnings += warnings
    for anchor_path in anchors:
        try:
            anchor = _load_json(anchor_path)
        except (OSError, json.JSONDecodeError) as exc:
            report.errors.append(f"anchor {anchor_path.name}: unreadable ({type(exc).__name__})")
            continue
        if anchor.get("dataset") != dataset.manifest["name"]:
            report.errors.append(f"anchor {anchor_path.name} belongs to dataset {anchor.get('dataset')!r}")
            continue
        report.errors += audit.check_anchor(log_path, anchor)
