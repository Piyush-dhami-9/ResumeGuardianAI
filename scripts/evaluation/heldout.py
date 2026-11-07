"""Held-out test-run policy: who may run the frozen test split, and how often.

Development runs (``--split dev``) are never restricted. A held-out test run of
a non-illustrative dataset needs:

* ``--purpose``: the pre-registered reason for the run;
* ``--authorized-by <id>``: a person with the ``test_authorizer`` role in the
  schema 2.0 manifest (schema 1.0 has no people registry, so only the id format
  is checked);
* budget left for the **current freeze**. The budget is
  ``manifest.test_policy.max_runs_per_freeze`` (default
  :data:`DEFAULT_MAX_RUNS_PER_FREEZE`) plus every ``authorize-test-run`` grant
  recorded in ``audit.jsonl`` since the last freeze. A grant needs an
  authorizer and a written reason. A new freeze, which needs a recorded reset,
  starts a new budget.

Runs are counted from the dataset's ``audit.jsonl``, which records every
non-illustrative test run, so a new ``--out`` folder or a deleted run log does
not refill the budget. Illustrative datasets are format demonstrations: their
runs are counted per run log and not limited.

**One enforcement point.** The checks and the recording happen inside
``harness.evaluate`` (via :func:`authorize` and :func:`record`), so the CLI and
direct Python calls follow the same rules. ``allow_test=True`` only says "I mean
to evaluate the test split"; it never authorizes a run.

**What an authorization is, and is not.** An authorizer id such as ``own01`` is
a pseudonymous label registered in ``manifest.json``. Typing it records *a
claim* that this person approved the run; nothing checks that the human at the
keyboard is that person. The logs give an auditable record of who was named,
when, why and how many runs a freeze has had, and they make later edits
evident (see ``audit.py``). They are not cryptographic proof of identity and
not tamper-proof: anyone with write access to the dataset, the reports folder
and any key file can call the evaluation code with any registered id, or rewrite
the logs consistently. Authenticating an external supervisor would need, at
least: a signing key held only by that person (for example a GPG/SSH or
minisign key); each grant signed by that key over the dataset name, the frozen
test-split checksum, the run count and the reason; the supervisor's public key
pinned outside the dataset (e.g. committed to the repository); this code
verifying the signature before counting the grant; and an anchor of the audit
log head sent to the supervisor after each run (``audit-anchor``), so that a
later rewrite is detectable against a copy the developer cannot change. None of
this is implemented.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scripts.evaluation import audit

DEFAULT_MAX_RUNS_PER_FREEZE = 1
GRANT = "authorize_test_run"
AUTHORIZER_ROLE = "test_authorizer"
MIN_REASON = 20
_PERSON_ID = re.compile(r"^[a-z]{1,8}[0-9]{2,4}$")


@dataclass(frozen=True)
class Budget:
    """Held-out test runs used and allowed since the last freeze."""

    used: int
    allowed: int
    freeze_seq: int | None

    @property
    def remaining(self) -> int:
        return max(self.allowed - self.used, 0)


def _since_last_freeze(entries: list[dict[str, Any]]) -> tuple[int | None, list[dict[str, Any]]]:
    freezes = [e["seq"] for e in entries if e.get("action") == audit.FREEZE]
    start = freezes[-1] if freezes else None
    return start, [e for e in entries if start is None or e["seq"] > start]


def budget(dataset: Any, run_log: Path | None = None) -> Budget:
    """Runs used and allowed for the current freeze of ``dataset``."""
    entries = audit.read(dataset.root / audit.AUDIT_FILE)
    start, recent = _since_last_freeze(entries)
    policy = dataset.manifest.get("test_policy") or {}
    allowed = int(policy.get("max_runs_per_freeze", DEFAULT_MAX_RUNS_PER_FREEZE))
    allowed += sum(int(e.get("runs", 0)) for e in recent if e.get("action") == GRANT)
    used = sum(1 for e in recent if e.get("action") == audit.RUN and e.get("split") == "test")
    if run_log is not None:
        # A run-log entry counts for this freeze when the dataset-log position it recorded is
        # after the freeze (a reset and re-freeze can reproduce the same checksum).
        checksum = dataset.manifest["splits"]["test"].get("sha256")
        logged = sum(1 for e in audit.read(run_log) if e.get("split") == "test"
                     and e.get("dataset") == dataset.manifest["name"] and e.get("test_split_checksum") == checksum
                     and (start is None or int((e.get("dataset_audit_head") or {}).get("seq", -1)) > start))
        used = max(used, logged)
    return Budget(used, allowed, start)


def check_authorizer(dataset: Any, person: str | None) -> str | None:
    """Why ``person`` may not authorize held-out test runs (None if they may)."""
    if not person:
        return "a held-out test run needs --authorized-by <id> (a person with the test_authorizer role)"
    if not _PERSON_ID.match(person):
        return f"'{person}' is not a pseudonymous id (e.g. own01)"
    if dataset.schema_version == "2.0":
        roles = {p["id"]: set(p["roles"]) for p in dataset.manifest["people"]}
        if AUTHORIZER_ROLE not in roles.get(person, set()):
            return f"'{person}' does not have the {AUTHORIZER_ROLE} role in manifest.json"
    return None


def authorize_run(dataset: Any, person: str | None, run_log: Path | None) -> tuple[str | None, Budget]:
    """(refusal reason or None, budget) for one more held-out test run."""
    current = budget(dataset, run_log)
    if dataset.is_illustrative:
        return None, current
    problem = check_authorizer(dataset, person)
    if problem:
        return problem, current
    if current.remaining == 0:
        return (f"the test-run budget for this freeze is used up ({current.used} of {current.allowed}). An "
                "authorizer can allow one more with authorize-test-run --by <id> --reason \"...\"; the grant "
                "is logged and every later report shows it"), current
    return None, current


def grant(dataset: Any, person: str, reason: str, runs: int = 1) -> dict[str, Any]:
    """Record a grant of extra held-out test runs for the current freeze."""
    problem = check_authorizer(dataset, person)
    if problem:
        raise PermissionError(problem)
    if dataset.is_illustrative:
        raise PermissionError("illustrative datasets have no test-run budget")
    if not dataset.manifest["splits"]["test"].get("frozen"):
        raise PermissionError("the test split is not frozen")
    if len(reason.strip()) < MIN_REASON:
        raise PermissionError(f"the reason must be at least {MIN_REASON} characters")
    if not 1 <= runs <= 5:
        raise PermissionError("grant between 1 and 5 runs at a time")
    return audit.append(dataset.root / audit.AUDIT_FILE, GRANT, by=person, runs=runs, reason=reason.strip(),
                        test_split_sha256=dataset.manifest["splits"]["test"]["sha256"])


def grants(dataset: Any) -> list[dict[str, Any]]:
    """Grant entries for the current freeze (for reports)."""
    return [e for e in _since_last_freeze(audit.read(dataset.root / audit.AUDIT_FILE))[1] if e.get("action") == GRANT]


def next_test_run_number(dataset: Any, run_log: Path | None = None) -> int:
    """Number of the next held-out test run (counted in both logs; the larger count wins)."""
    in_log = sum(1 for e in audit.read(run_log) if e.get("split") == "test"
                 and e.get("dataset") == dataset.manifest["name"]) if run_log is not None else 0
    in_dataset = sum(1 for e in audit.read(dataset.root / audit.AUDIT_FILE)
                     if e.get("action") == audit.RUN and e.get("split") == "test")
    return max(in_log, in_dataset) + 1


def authorize(dataset: Any, purpose: str | None, person: str | None, run_log: Path | None) -> dict[str, Any]:
    """Apply the test-run policy to one held-out run; raise PermissionError if it is not allowed.

    Called by ``harness.evaluate`` for every test-split evaluation, whatever the caller.
    Returns the authorization details that :func:`record` writes to the logs.
    """
    if not dataset.is_illustrative and not (purpose or "").strip():
        raise PermissionError("a held-out test run needs a purpose (the pre-registered reason for this run)")
    refusal, current = authorize_run(dataset, person, run_log)
    if refusal:
        raise PermissionError(refusal)
    return {"authorized_by": person, "run_in_freeze": current.used + 1,
            "budget_for_freeze": None if dataset.is_illustrative else current.allowed,
            "grants_for_freeze": len(grants(dataset)), "purpose": purpose,
            "test_run_number": next_test_run_number(dataset, run_log)}


def record(dataset: Any, authorization: dict[str, Any], run_log: Path | None) -> dict[str, Any]:
    """Record a permitted held-out run in the dataset's ``audit.jsonl`` (non-illustrative datasets).

    ``run_seq`` is the position the run will take in ``run_log``, so the caller must append its
    run-log entry next, with the returned ``run_id`` (``validate`` checks the cross-reference).
    Without ``run_log`` (a direct Python call) the run is recorded in the dataset log only.
    """
    entry = {**authorization, "run_id": secrets.token_hex(8), "dataset_audit_head": None}
    if not dataset.is_illustrative:
        dataset_log = dataset.root / audit.AUDIT_FILE
        audit.append(dataset_log, audit.RUN, split="test", run_log=str(run_log) if run_log is not None else None,
                     run_seq=len(audit.read(run_log)) if run_log is not None else None,
                     **{k: v for k, v in entry.items() if k != "dataset_audit_head"})
        entry["dataset_audit_head"] = audit.head(dataset_log)
    return entry
