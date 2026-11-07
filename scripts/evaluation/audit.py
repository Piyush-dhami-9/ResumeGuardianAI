"""Append-only, hash-chained logs (dataset audit trail and evaluation run log).

Evaluation data lives in git-ignored folders, so git history cannot show how it
changed. Each log line is a JSON object holding a sequence number, the SHA-256
of the previous entry (``prev``) and its own hash (``hash``).

What is detected, and how:

=========================================  ==========================================================
Change to a log                             Detected by
=========================================  ==========================================================
Editing, deleting or reordering an entry    the hash chain (:func:`verify`)
A partly written or corrupted last line     JSON parsing (:func:`verify`)
Truncating the end of the log               anchors: the head ``(seq, hash)`` recorded elsewhere,
                                            either automatically (every evaluation run records the
                                            dataset log head in the reports folder's ``runs.jsonl``,
                                            and the dataset log records each run's ``runs.jsonl``
                                            entry) or exported with ``audit-anchor`` and kept
                                            outside the machine (:func:`check_anchor`)
Rewriting the whole log consistently        an anchor taken before the rewrite, or a MAC key
                                            (``RG_AUDIT_KEY_FILE``) that the person rewriting
                                            does not have (:func:`verify_report` with ``key``)
Hiding held-out test runs                   each test run is recorded in both logs; removing it
                                            from one breaks the other's anchor
=========================================  ==========================================================

**Trust boundary.** Everything here runs on one machine under one user account.
Somebody with write access to the dataset, the reports folder and the key file
can rewrite all of them consistently, and no local mechanism can prevent that.
The logs make tampering *evident* to a later reader who holds something the
tamperer could not change: an anchor kept off the machine (printed, e-mailed to
a supervisor, or committed to the main repository, since it holds only hashes)
or a key stored outside the dataset. Timestamps come from the local clock and
are not trusted. This is tamper evidence, not tamper proofing.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AUDIT_FILE = "audit.jsonl"
RUN_LOG_FILE = "runs.jsonl"
GENESIS = "0" * 64
#: Audit actions that change the frozen state of the test split.
FREEZE = "freeze_test"
RESET = "reset_test_freeze"
RUN = "evaluation_run"
#: Environment variable naming a file that holds the optional MAC key.
KEY_ENV = "RG_AUDIT_KEY_FILE"
ANCHOR_FORMAT = "1.0"
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class AuditError(RuntimeError):
    """A log cannot be extended or a key cannot be used."""


def _entry_hash(entry: dict[str, Any]) -> str:
    body = {k: v for k, v in entry.items() if k not in ("hash", "mac", "key_id")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# --------------------------------------------------------------------------- #
# Optional MAC key
# --------------------------------------------------------------------------- #
def _outside_project(path: Path) -> bool:
    try:
        path.resolve().relative_to(PROJECT_ROOT)
    except ValueError:
        return True
    return False


def create_key(path: Path) -> str:
    """Write a new random key to ``path`` (outside the repository, never overwritten); return its id."""
    if not _outside_project(path):
        raise AuditError("the audit key must be stored outside the repository (and outside the dataset)")
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_hex(32)
    with path.open("x", encoding="utf-8") as handle:
        handle.write(key + "\n")
    path.chmod(0o600)
    return key_id(key.encode())


def load_key(path: Path | str | None = None) -> bytes | None:
    """The MAC key from ``path`` or ``$RG_AUDIT_KEY_FILE`` (None when neither is set)."""
    source = path or os.environ.get(KEY_ENV)
    if not source:
        return None
    key_path = Path(source).expanduser()
    if not _outside_project(key_path):
        raise AuditError("the audit key must be stored outside the repository")
    key = key_path.read_text(encoding="utf-8").strip().encode()
    if len(key) < 32:
        raise AuditError(f"{key_path} does not hold a usable key")
    return key


def key_id(key: bytes) -> str:
    """Short public identifier of a key (safe to store in the log)."""
    return hashlib.sha256(b"rg-audit-key-id\0" + key).hexdigest()[:16]


def _mac(key: bytes, entry_hash: str) -> str:
    return hmac.new(key, entry_hash.encode(), hashlib.sha256).hexdigest()


# --------------------------------------------------------------------------- #
# Reading and verifying
# --------------------------------------------------------------------------- #
def read(path: Path) -> list[dict[str, Any]]:
    """All entries of the log at ``path`` (empty if it does not exist)."""
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def verify_report(path: Path, key: bytes | None = None) -> tuple[list[str], list[str]]:
    """(errors, warnings) for the log at ``path``; MACs are checked when ``key`` is given."""
    errors: list[str] = []
    warnings: list[str] = []
    try:
        entries = read(path)
    except json.JSONDecodeError as exc:
        return [f"{path.name}: unreadable line ({exc.msg}); the log was truncated or corrupted"], []
    previous = GENESIS
    authenticated_from: int | None = None
    for index, entry in enumerate(entries):
        if entry.get("seq") != index:
            errors.append(f"{path.name}: entry {index} has sequence {entry.get('seq')!r}")
        if entry.get("prev") != previous:
            errors.append(f"{path.name}: entry {index} does not follow the previous entry (chain broken)")
        if entry.get("hash") != _entry_hash(entry):
            errors.append(f"{path.name}: entry {index} was modified after it was written")
        if "mac" in entry and authenticated_from is None:
            authenticated_from = index
        if authenticated_from is not None and "mac" not in entry:
            errors.append(f"{path.name}: entry {index} has no MAC although earlier entries do "
                          "(appended without the key, or rewritten)")
        if key is not None and "mac" in entry:
            if entry.get("key_id") != key_id(key):
                errors.append(f"{path.name}: entry {index} was authenticated with a different key")
            elif not hmac.compare_digest(str(entry["mac"]), _mac(key, str(entry.get("hash")))):
                errors.append(f"{path.name}: entry {index} has an invalid MAC (rewritten without the key)")
        previous = entry.get("hash", "")
    if key is not None and entries:
        if authenticated_from is None:
            warnings.append(f"{path.name}: an audit key is configured but no entry is authenticated (log written "
                            "without the key, or rewritten); rewriting cannot be ruled out")
        elif authenticated_from > 0:
            warnings.append(f"{path.name}: entries 0-{authenticated_from - 1} predate the audit key and are "
                            "protected only by the hash chain")
    elif authenticated_from is not None:
        warnings.append(f"{path.name}: entries carry MACs that were not checked (set {KEY_ENV} to verify them)")
    return errors, warnings


def verify(path: Path, key: bytes | None = None) -> list[str]:
    """Problems with the chain at ``path`` (empty list = intact)."""
    return verify_report(path, key)[0]


def head(path: Path) -> dict[str, Any] | None:
    """``{"seq", "hash"}`` of the last entry (None for an empty log)."""
    entries = read(path)
    return {"seq": entries[-1]["seq"], "hash": entries[-1]["hash"]} if entries else None


def contains(entries: list[dict[str, Any]], seq: int, entry_hash: str) -> str | None:
    """None if entry ``seq`` has ``entry_hash``; otherwise "truncated" or "rewritten"."""
    if seq >= len(entries):
        return "truncated"
    return None if entries[seq].get("hash") == entry_hash else "rewritten"


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #
def append(path: Path, action: str, key: bytes | None = None, **fields: Any) -> dict[str, Any]:
    """Append an entry and return it. Refuses to extend a broken or authenticated-without-key chain.

    The key defaults to ``$RG_AUDIT_KEY_FILE``. Once a log holds authenticated
    entries, every later entry must be authenticated with the same key.
    """
    key = key if key is not None else load_key()
    problems = verify(path, key)
    if problems:
        raise AuditError("; ".join(problems))
    entries = read(path)
    macs = [e for e in entries if "mac" in e]
    if macs and key is None:
        raise AuditError(f"{path.name} is authenticated; set {KEY_ENV} to the key file to extend it")
    entry: dict[str, Any] = {
        "seq": len(entries),
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "action": action,
        **fields,
        "prev": entries[-1]["hash"] if entries else GENESIS,
    }
    entry["hash"] = _entry_hash(entry)
    if key is not None:
        entry["key_id"] = key_id(key)
        entry["mac"] = _mac(key, entry["hash"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def last_freeze_event(entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The most recent freeze or reset entry."""
    events = [e for e in entries if e.get("action") in (FREEZE, RESET)]
    return events[-1] if events else None


# --------------------------------------------------------------------------- #
# Anchors and cross-log checks
# --------------------------------------------------------------------------- #
def make_anchor(path: Path, dataset: str) -> dict[str, Any]:
    """An anchor for the current head of ``path`` (holds only hashes; safe to keep anywhere)."""
    current = head(path)
    if current is None:
        raise AuditError(f"{path.name} is empty; nothing to anchor")
    return {"anchor_format": ANCHOR_FORMAT, "dataset": dataset, "log": path.name, **current,
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def check_anchor(path: Path, anchor: dict[str, Any]) -> list[str]:
    """Problems if the log at ``path`` no longer extends ``anchor``."""
    try:
        seq, entry_hash = int(anchor["seq"]), str(anchor["hash"])
    except (KeyError, TypeError, ValueError):
        return ["anchor file is malformed"]
    state = contains(read(path), seq, entry_hash)
    if state == "truncated":
        return [f"{path.name} was truncated: an anchor from {anchor.get('created')} records entry {seq}, "
                "which no longer exists"]
    if state == "rewritten":
        return [f"{path.name} was rewritten: entry {seq} differs from the anchor taken {anchor.get('created')}"]
    return []


def cross_check(dataset_log: Path, dataset: str, extra_run_logs: tuple[Path, ...] = ()) -> tuple[list[str], list[str]]:
    """Check the dataset log and every run log that references it against each other.

    * Each ``evaluation_run`` entry in the dataset log names a run log, the
      position its entry will take there and a random run id; that entry must
      still exist and carry the same id.
    * Each run-log entry for this dataset records the dataset log head *after*
      the run was recorded there; that entry must still exist in the dataset log.
    """
    errors: list[str] = []
    warnings: list[str] = []
    entries = read(dataset_log)
    run_logs = {Path(e["run_log"]) for e in entries if e.get("action") == RUN and e.get("run_log")}
    run_logs |= {p for p in extra_run_logs if p.is_file()}
    for entry in entries:
        if entry.get("action") != RUN or not entry.get("run_log"):
            continue
        run_log = Path(entry["run_log"])
        if not run_log.is_file():
            warnings.append(f"{dataset_log.name}: run log for the {entry.get('split')} run at "
                            f"{entry.get('timestamp')} is missing ({run_log.name} deleted or moved); the run "
                            "itself is still recorded here")
            continue
        runs = read(run_log)
        seq = int(entry["run_seq"])
        state = ("truncated" if seq >= len(runs)
                 else None if runs[seq].get("run_id") == entry.get("run_id") else "rewritten")
        if state:
            errors.append(f"{run_log.name} was {state}: the {entry.get('split')} run recorded in "
                          f"{dataset_log.name} at {entry.get('timestamp')} is no longer in it")
    for run_log in sorted(run_logs):
        try:
            runs = read(run_log)
        except json.JSONDecodeError:
            errors.append(f"{run_log}: unreadable")
            continue
        for run in runs:
            anchor = run.get("dataset_audit_head")
            if run.get("dataset") != dataset or not anchor:
                continue
            state = contains(entries, int(anchor["seq"]), str(anchor["hash"]))
            if state:
                errors.append(f"{dataset_log.name} was {state}: the run at {run.get('timestamp')} recorded its "
                              f"entry {anchor['seq']}")
    return errors, warnings
