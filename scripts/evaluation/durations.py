"""Duration coverage (D16): how many valid records carry ``duration_minutes``.

Supplementary metadata only. Nothing here feeds an ATS score, label, metric, agreement figure,
ranking or acceptance decision: the harness only places this summary beside the metrics in the
report. Under the owner's implementation direction of 2026-11-10 (``eval/ERRATA.md``) the field is
optional under every guidelines version; D16 itself is still pending.

Definitions, per record category:

* **eligible**: valid records the dataset loaded (schema-valid, submitted or adjudicated, in the
  split). Drafts and records that fail validation are never loaded, so they are never eligible.
* **recorded**: eligible records with a whole number of minutes from 1 to 480 (the schema range).
* **omitted** / **explicit_null**: eligible records without the field / with ``null``.
  **missing** is their sum. Nothing is filled in: a missing value is never read as 0.
* **coverage_percent**: recorded / eligible × 100, or ``None`` when nothing is eligible.
* **excluded_invalid**: values present but outside that range (for example 0). They are never
  counted as recorded and never enter the denominator. In a loaded dataset this is always 0,
  because validation already rejects such records.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

#: The schema's range for a recorded duration, in whole minutes.
MINIMUM_MINUTES, MAXIMUM_MINUTES = 1, 480
NOTE = ("Supplementary metadata (D16, still pending; see eval/ERRATA.md). duration_minutes is optional under "
        "every guidelines version. These counts are not used in any ATS score, metric, agreement figure, "
        "ranking or acceptance decision.")


def state(item: Mapping[str, Any]) -> str:
    """``recorded``, ``omitted``, ``explicit_null`` or ``invalid`` for one record's duration."""
    if "duration_minutes" not in item:
        return "omitted"
    value = item["duration_minutes"]
    if value is None:
        return "explicit_null"
    if isinstance(value, int) and not isinstance(value, bool) and MINIMUM_MINUTES <= value <= MAXIMUM_MINUTES:
        return "recorded"
    return "invalid"


def _counts(states: list[str]) -> dict[str, Any]:
    eligible = len(states) - states.count("invalid")
    recorded, omitted, null = states.count("recorded"), states.count("omitted"), states.count("explicit_null")
    return {"eligible": eligible, "recorded": recorded, "missing": omitted + null, "omitted": omitted,
            "explicit_null": null,
            "coverage_percent": round(100 * recorded / eligible, 2) if eligible else None,
            "excluded_invalid": states.count("invalid")}


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def summarize(entries: Iterable[tuple[str, Mapping[str, Any]]]) -> dict[str, Any]:
    """Coverage of ``(guidelines_version, item)`` entries, with a breakdown per guidelines version.

    The per-version figures add up to the totals.
    """
    by_version: dict[str, list[str]] = {}
    for version, item in entries:
        by_version.setdefault(version, []).append(state(item))
    summary = _counts([s for states in by_version.values() for s in states])
    summary["by_guidelines_version"] = {v: _counts(by_version[v]) for v in sorted(by_version, key=_version_key)}
    return summary


def coverage(dataset: Any, split: str) -> dict[str, Any]:
    """Duration coverage of the individual annotations, pair ratings and adjudications in ``split``."""
    resumes, jobs = map(set, dataset.split_ids(split))
    in_split = {"resumes": resumes, "jobs": jobs}
    annotations = [(record["record"]["guidelines_version"], record["record"])
                   for (folder, item_id), records in sorted(dataset.individual.items()) if item_id in in_split[folder]
                   for _, record in sorted(records.items())]
    documents = [(reference["record"]["guidelines_version"], reference["record"])
                 for folder, store in (("resumes", dataset.resumes), ("jobs", dataset.jobs))
                 for item_id, reference in sorted(store.items())
                 if item_id in in_split[folder] and (reference.get("record") or {}).get("kind") == "adjudicated"]
    pairs = sorted(dataset.split_pairs(split), key=lambda p: (p["resume_id"], p["job_id"]))
    keys = [(p["resume_id"], p["job_id"]) for p in pairs]
    ratings = [(meta["guidelines_version"], meta) for key in keys
               for _, meta in sorted(dataset.rating_metadata.get(key, {}).items())]
    outcomes = [(p["adjudication"]["guidelines_version"], p["adjudication"]) for p in pairs if p.get("adjudication")]
    return {
        "note": NOTE,
        "split": split,
        "individual_annotations": summarize(annotations),
        "pair_ratings": summarize(ratings),
        "adjudications": {**summarize(documents + outcomes),
                          "by_kind": {"documents": summarize(documents), "pairs": summarize(outcomes)}},
    }
