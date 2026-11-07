"""Deterministic, seeded, group-aware dev/test split assignment (schema 2.0).

Documents are assigned in **components**, never one by one. A component holds:

* every document sharing a ``group_id`` within a folder (same person, persona,
  template or posting), and
* every resume group and job group linked by a designed pair in ``pairs.json``,
  so no pair can cross the dev/test boundary.

Components are ordered by ``sha256(f"{seed}:{component id}")``, which depends
only on the seed and the documents' ids and groups. It does not depend on file
order, Python's ``random`` implementation or the platform, so the same inputs
and seed give the same split everywhere. Walking that order, a component goes
to test while that keeps every (folder, stratum) cell at or below its target
(allocated by largest remainder, so each folder's total is
``round(test_fraction x n)``); otherwise it goes to dev. Resumes and
jobs have separate stratification keys (e.g. job family, seniority and layout
for resumes; job family and seniority for jobs). Without keys each folder is one
cell.

Documents whose metadata sets ``dev_only`` (pilot documents, documents the rule
developer has seen) always go to dev. The manifest records the seed, fraction,
strata, algorithm and two hashes: one of the inputs and one of the result.
Validation recomputes the result from the recorded seed and fails if the manifest
was edited by hand.

Pairs should normally be designed **after** the split, within each split. If
pairs already exist and connect most documents, the components become large and
the split can miss its target; this is reported as a warning.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ALGORITHM = "seeded-grouped-v1"  # unreleased; stratification is per (folder, stratum) cell
METHOD = "seeded"
FOLDERS = ("resumes", "jobs")

DocKey = tuple[str, str]


@dataclass(frozen=True)
class DocumentInfo:
    """What the splitter needs to know about one document."""

    folder: str
    item_id: str
    group_id: str
    stratum: str = "all"
    dev_only: bool = False


@dataclass
class SplitAssignment:
    """Result of :func:`assign_splits`."""

    splits: dict[str, dict[str, list[str]]]
    inputs_sha256: str
    assignment_sha256: str
    targets: dict[str, int]  # "folder:stratum" -> test target
    achieved: dict[str, int]
    components: int
    warnings: list[str] = field(default_factory=list)


def _sha(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


Strata = dict[str, list[str]]  # folder -> metadata keys


def normalise_strata(stratify: Strata | list[str] | None) -> Strata:
    """Per-folder stratification keys; a plain list applies to both folders."""
    if stratify is None:
        return {folder: [] for folder in FOLDERS}
    if isinstance(stratify, list):
        return {folder: list(stratify) for folder in FOLDERS}
    return {folder: list(stratify.get(folder, [])) for folder in FOLDERS}


def inputs_sha256(documents: list[DocumentInfo], pairs: list[tuple[str, str]], seed: int,
                  test_fraction: float, stratify: Strata | list[str] | None) -> str:
    """Hash of everything that determines the assignment."""
    return _sha({"algorithm": ALGORITHM, "seed": seed, "test_fraction": test_fraction,
                 "stratify": normalise_strata(stratify),
                 "documents": sorted([d.folder, d.item_id, d.group_id, d.stratum, d.dev_only] for d in documents),
                 "pairs": sorted([r, j] for r, j in pairs)})


def assignment_sha256(splits: dict[str, dict[str, list[str]]]) -> str:
    """Hash of a split assignment (order-independent)."""
    return _sha({split: {folder: sorted(splits[split][folder]) for folder in FOLDERS} for split in ("dev", "test")})


class _UnionFind:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, node: str) -> str:
        self.parent.setdefault(node, node)
        while self.parent[node] != node:
            self.parent[node] = self.parent[self.parent[node]]
            node = self.parent[node]
        return node

    def union(self, a: str, b: str) -> None:
        root_a, root_b = self.find(a), self.find(b)
        if root_a != root_b:
            self.parent[max(root_a, root_b)] = min(root_a, root_b)


def _round_half_up(value: float) -> int:
    return int(value + 0.5)


def _allocate_targets(totals: Counter[str], test_fraction: float, seed: int) -> dict[str, int]:
    """Per-cell test targets by largest remainder, so each folder's total is ``round(fraction x n)``.

    Rounding every small cell separately would undershoot the test fraction
    (a 1-document cell rounds to 0). Leftover places go to the cells with the
    largest fractional remainder; ties are broken by a seeded hash.
    """
    targets: dict[str, int] = {}
    for folder in FOLDERS:
        cells = {c: n for c, n in totals.items() if c.startswith(f"{folder}:")}
        exact = {c: test_fraction * n for c, n in cells.items()}
        base = {c: int(v) for c, v in exact.items()}
        missing = _round_half_up(test_fraction * sum(cells.values())) - sum(base.values())
        order = sorted(cells, key=lambda c: (-(exact[c] - base[c]),
                                             hashlib.sha256(f"{seed}:{c}".encode()).hexdigest()))
        for c in order[:max(missing, 0)]:
            base[c] += 1
        targets.update(base)
    return dict(sorted(targets.items()))


def assign_splits(documents: list[DocumentInfo], pairs: list[tuple[str, str]], seed: int,
                  test_fraction: float, stratify: Strata | list[str] | None = None) -> SplitAssignment:
    """Assign every document to dev or test. Pure and deterministic.

    Each document belongs to the cell ``(folder, stratum)``; its stratum comes
    from that folder's own stratification keys, so resumes and jobs can be
    stratified on different dimensions. Cell targets are allocated by largest
    remainder so each folder's test total is ``round(test_fraction x n)``. A
    component goes to test only if no cell it touches would exceed its target.
    """
    if not 0 < test_fraction < 1:
        raise ValueError("test_fraction must be between 0 and 1")
    strata = normalise_strata(stratify)
    by_key = {(d.folder, d.item_id): d for d in documents}
    if len(by_key) != len(documents):
        raise ValueError("duplicate document ids")
    warnings: list[str] = []

    groups = _UnionFind()
    for d in documents:
        groups.find(f"{d.folder}:{d.group_id}")
    for resume_id, job_id in pairs:
        resume, job = by_key.get(("resumes", resume_id)), by_key.get(("jobs", job_id))
        if resume is None or job is None:
            raise ValueError(f"pair ({resume_id}, {job_id}) refers to an unknown document")
        groups.union(f"resumes:{resume.group_id}", f"jobs:{job.group_id}")
    members: dict[str, list[DocumentInfo]] = {}
    for d in documents:
        members.setdefault(groups.find(f"{d.folder}:{d.group_id}"), []).append(d)

    def cell(d: DocumentInfo) -> str:
        return f"{d.folder}:{d.stratum}"

    components = sorted(members.items(), key=lambda item: hashlib.sha256(f"{seed}:{item[0]}".encode()).hexdigest())
    totals = Counter(cell(d) for d in documents)
    targets = _allocate_targets(totals, test_fraction, seed)
    achieved = {c: 0 for c in targets}
    splits: dict[str, dict[str, list[str]]] = {"dev": {f: [] for f in FOLDERS}, "test": {f: [] for f in FOLDERS}}

    for _, docs in components:
        sizes = Counter(cell(d) for d in docs)
        fits = all(achieved[c] + n <= targets[c] for c, n in sizes.items())
        to_test = fits and not any(d.dev_only for d in docs)
        for d in docs:
            splits["test" if to_test else "dev"][d.folder].append(d.item_id)
        if to_test:
            for c, n in sizes.items():
                achieved[c] += n
    for assigned in splits.values():
        for folder in FOLDERS:
            assigned[folder].sort()

    largest = max((len(docs) for _, docs in components), default=0)
    if documents and largest > len(documents) / 2:
        warnings.append(f"one component holds {largest} of {len(documents)} documents (pairs or groups connect "
                        "them); design pairs after the split, within each split")
    for c in targets:
        if achieved[c] < targets[c]:
            warnings.append(f"stratum '{c}': {achieved[c]} of {targets[c]} target test documents "
                            "(components too large, spanning strata, or dev_only)")
    return SplitAssignment(splits, inputs_sha256(documents, pairs, seed, test_fraction, strata),
                           assignment_sha256(splits), targets, achieved, len(components), warnings)


# --------------------------------------------------------------------------- #
# Reading a v2 dataset folder
# --------------------------------------------------------------------------- #
def _stratum(meta: dict[str, Any], stratify_by: list[str]) -> str:
    values = [str((meta.get("metadata") or {}).get(key, "unspecified")) for key in stratify_by]
    return "|".join(values) if values else "all"


def read_inputs(root: Path, stratify: Strata | list[str] | None) -> tuple[list[DocumentInfo], list[tuple[str, str]]]:
    """Documents (from every ``<folder>/*.meta.json``) and designed pairs of a v2 dataset."""
    strata = normalise_strata(stratify)
    documents = []
    for folder in FOLDERS:
        for path in sorted((root / folder).glob("*.meta.json")):
            meta = json.loads(path.read_text(encoding="utf-8"))
            documents.append(DocumentInfo(folder, meta["id"], meta["group_id"], _stratum(meta, strata[folder]),
                                          bool(meta.get("dev_only", False))))
    pairs_path = root / "pairs.json"
    design = json.loads(pairs_path.read_text(encoding="utf-8")) if pairs_path.is_file() else []
    return documents, [(p["resume_id"], p["job_id"]) for p in design]


def procedure_record(assignment: SplitAssignment, seed: int, test_fraction: float,
                     stratify: Strata | list[str] | None, assigned_on: str) -> dict[str, Any]:
    """The ``split_procedure`` manifest entry for a seeded assignment."""
    strata = normalise_strata(stratify)
    return {"method": METHOD, "algorithm": ALGORITHM, "seed": seed, "test_fraction": test_fraction,
            "stratify_resumes": strata["resumes"], "stratify_jobs": strata["jobs"], "assigned_on": assigned_on, "inputs_sha256": assignment.inputs_sha256,
            "assignment_sha256": assignment.assignment_sha256}


def check_recorded_assignment(root: Path, manifest: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(errors, warnings) comparing the manifest splits with the recorded seeded procedure."""
    procedure = manifest.get("split_procedure") or {}
    if procedure.get("method") != METHOD:
        return [], []
    if procedure.get("algorithm") != ALGORITHM:
        return [f"split_procedure: unknown algorithm {procedure.get('algorithm')!r}"], []
    stratify_by = {"resumes": list(procedure.get("stratify_resumes") or []),
                   "jobs": list(procedure.get("stratify_jobs") or [])}
    documents, pairs = read_inputs(root, stratify_by)
    seed, fraction = procedure["seed"], procedure["test_fraction"]
    current = {split: {f: list(manifest["splits"][split][f]) for f in FOLDERS} for split in ("dev", "test")}
    if assignment_sha256(current) != procedure.get("assignment_sha256"):
        if inputs_sha256(documents, pairs, seed, fraction, stratify_by) == procedure.get("inputs_sha256"):
            return [("manifest splits differ from the recorded seeded assignment although no document, group, "
                     "stratum or pair changed (edited by hand?); re-run assign-splits")], []
        return [], [("documents, groups, strata or pairs changed after the seeded split; documents added later "
                     "were placed by hand (record why, or re-run assign-splits before freezing)")]
    if inputs_sha256(documents, pairs, seed, fraction, stratify_by) != procedure.get("inputs_sha256"):
        return [], [("documents, groups, strata or pairs changed after the seeded split; the recorded seed no "
                     "longer describes the split (record why, or re-run assign-splits before freezing)")]
    expected = assign_splits(documents, pairs, seed, fraction, stratify_by)
    if expected.assignment_sha256 != procedure.get("assignment_sha256"):
        return ["split_procedure: the recorded seed does not reproduce the recorded assignment"], []
    return [], []
