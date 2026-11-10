"""Tests for the Phase 5.2B readiness follow-up.

Covers inter-annotator agreement, seeded split assignment, text snapshots,
audit-log truncation/rewrite detection and the decision register. Every dataset
is a temporary copy of a committed FICTIONAL example.
"""

from __future__ import annotations

import json
import random
import re
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_evaluation_v2 import edit, make_synthetic, read, write  # noqa: E402

from scripts import evaluate as cli  # noqa: E402
from scripts.evaluation import agreement as ag  # noqa: E402
from scripts.evaluation import audit, decisions, snapshots  # noqa: E402
from scripts.evaluation import dataset as ds  # noqa: E402
from scripts.evaluation import splitting as sp  # noqa: E402
from scripts.evaluation.harness import evaluate  # noqa: E402
from scripts.evaluation.report import render_markdown  # noqa: E402

V1 = ROOT / "eval" / "examples" / "illustrative"
V2 = ROOT / "eval" / "examples" / "illustrative-v2"


@pytest.fixture()
def syn(tmp_path: Path) -> Path:
    return make_synthetic(tmp_path / "syn")


@pytest.fixture(autouse=True)
def no_audit_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(audit.KEY_ENV, raising=False)


def errors_of(root: Path, **kwargs: Any) -> list[str]:
    return ds.load_dataset(root, **kwargs)[1].errors


def warnings_of(root: Path, **kwargs: Any) -> list[str]:
    return ds.load_dataset(root, **kwargs)[1].warnings


# --------------------------------------------------------------------------- #
# 1. Inter-annotator agreement
# --------------------------------------------------------------------------- #
# Krippendorff (2011), "Computing Krippendorff's alpha-reliability", reliability data example.
_K = [[1, 2, 3, 3, 2, 1, 4, 1, 2, None, None, None],
      [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, None, 3],
      [None, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, None],
      [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, None]]
K_UNITS = [[v for v in column if v is not None] for column in zip(*_K)]


@pytest.mark.parametrize(("level", "expected"), [("nominal", 0.743), ("ordinal", 0.815), ("interval", 0.849)])
def test_alpha_matches_published_example(level: str, expected: float) -> None:
    value = ag.krippendorff_alpha(K_UNITS, level)
    assert value is not None and round(value, 3) == expected


def test_alpha_edge_cases() -> None:
    assert ag.krippendorff_alpha([["a", "a"], ["b", "b"]]) == pytest.approx(1.0)
    assert ag.krippendorff_alpha([["a", "a"], ["a", "a"]]) is None  # no variation: undefined
    assert ag.krippendorff_alpha([["a"], ["b"]]) is None  # nothing pairable
    with_singletons = K_UNITS + [[7], [9]]
    assert ag.krippendorff_alpha(with_singletons) == ag.krippendorff_alpha(K_UNITS)
    shuffled = [list(reversed(u)) for u in reversed(K_UNITS)]
    assert ag.krippendorff_alpha(shuffled, "ordinal") == pytest.approx(ag.krippendorff_alpha(K_UNITS, "ordinal"))
    with pytest.raises(ValueError):
        ag.krippendorff_alpha(K_UNITS, "ratio")


def test_set_agreement_is_symmetric_with_swapped_precision_recall() -> None:
    docs = [({"Python", "SQL", "Git"}, {"Python", "SQL"}), ({"Java"}, {"Java", "Go"})]
    ab = ag.set_agreement(docs)
    ba = ag.set_agreement([(b, a) for a, b in docs])
    assert ab["f1"] == ba["f1"] == pytest.approx(2 * 3 / (2 * 3 + 1 + 1), abs=1e-4)
    assert ab["precision_b_vs_a"] == ba["recall_b_vs_a"]
    assert ab["f1_ci95"] is None and "interval not reported" in ab["note"]


def test_mention_matching_exact_and_overlap() -> None:
    a = [{"skill": "Python", "span": [0, 10]}, {"skill": "SQL", "span": [20, 23]}]
    b = [{"skill": "Python", "span": [0, 5]}, {"skill": "SQL", "span": [20, 23]}, {"skill": "Go", "span": [0, 10]}]
    assert len(ag.match_mentions(a, b, exact=True)) == 1
    assert len(ag.match_mentions(a, b, exact=False)) == 2  # 5/10 overlap is exactly the 50 % threshold
    b[0]["span"] = [0, 4]
    assert len(ag.match_mentions(a, b, exact=False)) == 1
    # one-to-one: two mentions on one side cannot both match the same mention
    assert len(ag.match_mentions([{"skill": "Go", "span": [0, 2]}] * 2, [{"skill": "Go", "span": [0, 2]}], True)) == 1


def test_bland_altman_and_tolerances() -> None:
    pairs = [(12.0, 10.0), (24.0, 24.0), (30.0, 36.0)]
    summary = ag.numeric_summary(pairs, [list(p) for p in pairs], (3, 6))
    assert summary["within_3"] == pytest.approx(2 / 3, abs=1e-4) and summary["within_6"] == 1.0
    assert summary["bland_altman"]["mean_difference"] == pytest.approx(-4 / 3, abs=1e-4)
    assert summary["krippendorff_alpha"] is None and "not reported" in summary["note"]


def test_small_samples_suppress_chance_corrected_coefficients(monkeypatch: pytest.MonkeyPatch) -> None:
    pairs = [("used", "used")] * 6 + [("used", "aspirational")] * 2 + [("negated", "negated")] * 2
    summary = ag.categorical_summary(pairs, [list(p) for p in pairs])
    assert summary["raw_agreement"] == 0.8 and summary["cohen_kappa"] is not None  # n = 10
    small = ag.categorical_summary(pairs[:9], [list(p) for p in pairs[:9]])
    assert small["cohen_kappa"] is None and small["krippendorff_alpha"] is None and "9 units" in small["note"]
    monkeypatch.setattr(ag, "MIN_UNITS", 1)
    assert ag.categorical_summary(pairs[:9], [list(p) for p in pairs[:9]])["cohen_kappa"] is not None


def test_agreement_on_example_reflects_deliberate_disagreements() -> None:
    dataset, report = ds.load_dataset(V2)
    assert report.ok and dataset is not None
    result = ag.compute(dataset)
    resumes = result["resumes"]["by_annotator_pair"]["ann01~ann02"]
    # ex2_r1: Docker is aspirational for ann01 and used for ann02.
    assert resumes["skills"]["used_skill_set"]["f1"] == pytest.approx(16 / 17, abs=1e-4)
    assert resumes["skills"]["context_on_matched_mentions"]["confusion"]["aspirational / used"] == 1
    assert resumes["skills"]["mentions_exact_span"]["f1"] == 1.0
    jobs = result["jobs"]["by_annotator_pair"]["ann01~ann02"]
    assert jobs["related_field_accepted"] == {"n": 2, "exact_agreement": 0.5}
    assert result["ratings"]["pairs"] == 3 and result["ratings"]["krippendorff_alpha_ordinal"] is None
    assert json.loads(json.dumps(result)) == result


def test_agreement_uses_individual_records_not_adjudicated(syn: Path) -> None:
    dataset, _ = ds.load_dataset(syn)
    before = ag.compute(dataset)  # type: ignore[arg-type]
    edit(syn / "adjudicated" / "resumes" / "ex2_r1.json", lambda d: d.update(experience_months=1))
    dataset, _ = ds.load_dataset(syn)
    assert ag.compute(dataset) == before  # type: ignore[arg-type]


def test_draft_records_are_left_out_of_agreement(syn: Path) -> None:
    edit(syn / "annotations" / "ann02" / "resumes" / "ex2_r1.json", lambda d: d["record"].update(status="draft"))
    dataset, _ = ds.load_dataset(syn)
    assert dataset is not None
    assert ag.compute(dataset)["resumes"]["documents"] == 2


def test_v1_has_no_extraction_agreement_but_rating_agreement() -> None:
    dataset, _ = ds.load_dataset(V1)
    result = ag.compute(dataset)  # type: ignore[arg-type]
    assert result["resumes"] is None and result["jobs"] is None
    assert "not available for schema 1.0" in result["notes"][0]
    assert result["ratings"]["pairs"] >= 1


def test_rating_alpha_with_enough_pairs() -> None:
    rng = random.Random(3)
    pairs = []
    for r in range(6):
        for j in range(4):
            base = rng.randrange(5)
            pairs.append({"resume_id": f"r{r}", "job_id": f"j{j}", "ratings": [
                {"rater": "a", "score": base}, {"rater": "b", "score": min(4, base + rng.choice((0, 0, 1)))}]})
    result = ag.rating_agreement(pairs)
    assert result["krippendorff_alpha_ordinal"] is not None and result["krippendorff_alpha_ordinal"] > 0.5
    assert result["ci95"] is not None and "resumes x" in result["ci_note"]


def test_agreement_in_report_and_cli(syn: Path, tmp_path: Path) -> None:
    dataset, _ = ds.load_dataset(syn)
    result = evaluate(dataset, "dev")  # type: ignore[arg-type]
    assert result["agreement"]["split"] == "dev" and result["agreement"]["resumes"]["documents"] == 2
    assert "## Inter-annotator agreement" in render_markdown(result)
    out = tmp_path / "agreement.json"
    assert cli.main(["agreement", str(syn), "--out", str(out)]) == 0
    assert cli.main(["agreement", str(syn), "--out", str(out)]) == 0
    assert out.is_file() and (tmp_path / "agreement-2.json").is_file()  # never overwritten
    assert read(out)["split"] == "all"


# --------------------------------------------------------------------------- #
# 2. Seeded, group-aware split assignment
# --------------------------------------------------------------------------- #
def _docs(n_resumes: int = 30, n_jobs: int = 12, groups: int = 4) -> list[sp.DocumentInfo]:
    families = ("data_ml", "software", "other")
    documents = [sp.DocumentInfo("resumes", f"r{i:02d}", f"g{i // groups}", families[i % 3]) for i in range(n_resumes)]
    documents += [sp.DocumentInfo("jobs", f"j{i:02d}", f"jg{i // 2}", families[i % 3]) for i in range(n_jobs)]
    return documents


def test_assignment_is_deterministic_and_order_independent() -> None:
    documents = _docs()
    first = sp.assign_splits(documents, [], seed=7, test_fraction=0.4)
    shuffled = documents[:]
    random.Random(1).shuffle(shuffled)
    again = sp.assign_splits(shuffled, [], seed=7, test_fraction=0.4)
    assert first.splits == again.splits and first.assignment_sha256 == again.assignment_sha256
    others = {sp.assign_splits(documents, [], seed=s, test_fraction=0.4).assignment_sha256 for s in range(8)}
    assert len(others) > 1  # the seed matters


def test_assignment_golden_value() -> None:
    """Guards cross-version stability: this must never change for algorithm seeded-grouped-v1."""
    documents = [sp.DocumentInfo("resumes", f"r{i}", f"g{i}") for i in range(5)]
    documents += [sp.DocumentInfo("jobs", f"j{i}", f"h{i}") for i in range(3)]
    result = sp.assign_splits(documents, [], seed=20261107, test_fraction=0.4)
    assert len(result.splits["test"]["resumes"]) == 2 and len(result.splits["test"]["jobs"]) == 1
    assert result.splits["test"] == {"resumes": ["r2", "r4"], "jobs": ["j0"]}


def test_groups_and_pairs_never_cross_splits() -> None:
    documents = _docs()
    pairs = [("r00", "j00"), ("r05", "j00"), ("r13", "j07"), ("r29", "j11")]
    for seed in range(20):
        result = sp.assign_splits(documents, pairs, seed=seed, test_fraction=0.4)
        where = {(f, i): s for s, folders in result.splits.items() for f, ids in folders.items() for i in ids}
        assert len(where) == len(documents)
        for group in {(d.folder, d.group_id) for d in documents}:
            assert len({where[(d.folder, d.item_id)] for d in documents if (d.folder, d.group_id) == group}) == 1
        for resume, job in pairs:
            assert where[("resumes", resume)] == where[("jobs", job)]
        for cell, target in result.targets.items():
            assert result.achieved[cell] <= target


def test_test_fraction_and_stratification() -> None:
    documents = [sp.DocumentInfo("resumes", f"r{i:02d}", f"g{i}", ("a", "b")[i % 2]) for i in range(20)]
    documents += [sp.DocumentInfo("jobs", f"j{i:02d}", f"h{i}", ("a", "b")[i % 2]) for i in range(10)]
    result = sp.assign_splits(documents, [], seed=1, test_fraction=0.4, stratify=["job_family"])
    assert result.targets == {"jobs:a": 2, "jobs:b": 2, "resumes:a": 4, "resumes:b": 4}
    assert result.achieved == result.targets and not result.warnings
    with pytest.raises(ValueError):
        sp.assign_splits(documents, [], seed=1, test_fraction=1.0)


def test_dev_only_documents_never_go_to_test() -> None:
    documents = [sp.DocumentInfo("resumes", f"r{i}", f"g{i}", dev_only=i < 4) for i in range(10)]
    for seed in range(10):
        result = sp.assign_splits(documents, [], seed=seed, test_fraction=0.4)
        assert not set(result.splits["test"]["resumes"]) & {"r0", "r1", "r2", "r3"}


def test_connected_pairs_are_warned() -> None:
    documents = [sp.DocumentInfo("resumes", f"r{i}", f"g{i}") for i in range(4)]
    documents += [sp.DocumentInfo("jobs", "j0", "h0")]
    result = sp.assign_splits(documents, [(f"r{i}", "j0") for i in range(4)], seed=0, test_fraction=0.4)
    assert any("one component holds 5" in w for w in result.warnings)
    with pytest.raises(ValueError, match="unknown document"):
        sp.assign_splits(documents, [("r9", "j0")], seed=0, test_fraction=0.4)


def _unassign(root: Path) -> None:
    def clear(d: dict[str, Any]) -> None:
        for split in ("dev", "test"):
            d["splits"][split].update(resumes=[], jobs=[])
        d["splits"]["test"].update(frozen=False, sha256=None)
    edit(root / "manifest.json", clear)


def test_cli_assign_splits_writes_logs_and_validates(syn: Path) -> None:
    _unassign(syn)
    base = ["assign-splits", str(syn), "--seed", "11", "--test-fraction", "0.4"]
    before = (syn / "manifest.json").read_bytes()
    assert cli.main(base) == 0
    assert (syn / "manifest.json").read_bytes() == before  # dry run
    assert cli.main(base + ["--write"]) == 0
    manifest = read(syn / "manifest.json")
    assert manifest["splits"]["test"]["resumes"] == ["ex2_r3"] and manifest["splits"]["test"]["jobs"] == ["ex2_j2"]
    assert manifest["split_procedure"]["method"] == "seeded" and manifest["split_procedure"]["seed"] == 11
    assert audit.read(syn / audit.AUDIT_FILE)[-1]["action"] == "assign_splits"
    assert errors_of(syn) == []
    assert cli.main(base + ["--write"]) == 2  # already assigned
    assert cli.main(base + ["--write", "--replace", "--by", "adj01", "--reason", "short"]) == 2
    assert cli.main(base + ["--write", "--replace", "--by", "adj01",
                            "--reason", "pairs redesigned after the pilot"]) == 0
    dataset, _ = ds.load_dataset(syn)
    assert any("assigned 2 times" in n for n in evaluate(dataset, "dev")["meta"]["limitations"])  # type: ignore[arg-type]


def test_hand_edited_seeded_split_is_rejected(syn: Path) -> None:
    _unassign(syn)
    assert cli.main(["assign-splits", str(syn), "--seed", "11", "--test-fraction", "0.4", "--write"]) == 0

    def swap(d: dict[str, Any]) -> None:
        d["splits"]["dev"]["resumes"].remove("ex2_r2")
        d["splits"]["test"]["resumes"].append("ex2_r2")
    edit(syn / "manifest.json", swap)
    assert any("differ from the recorded seeded assignment" in e for e in errors_of(syn))


def test_documents_added_after_seeded_split_are_warned(syn: Path) -> None:
    _unassign(syn)
    assert cli.main(["assign-splits", str(syn), "--seed", "11", "--test-fraction", "0.4", "--write"]) == 0
    edit(syn / "resumes" / "ex2_r2.meta.json", lambda d: d.update(group_id="g_changed"))
    assert any("changed after the seeded split" in w for w in warnings_of(syn))


def test_assign_splits_refusals(syn: Path, tmp_path: Path) -> None:
    v1 = tmp_path / "v1"
    shutil.copytree(V1, v1)
    assert cli.main(["assign-splits", str(v1), "--seed", "1", "--test-fraction", "0.4"]) == 2
    v2 = tmp_path / "v2"
    shutil.copytree(V2, v2)
    assert cli.main(["assign-splits", str(v2), "--seed", "1", "--test-fraction", "0.4", "--write"]) == 2  # frozen


def test_dev_only_in_test_and_unlisted_documents(syn: Path) -> None:
    edit(syn / "resumes" / "ex2_r3.meta.json", lambda d: d.update(dev_only=True))
    assert any("marked dev_only" in e for e in errors_of(syn))
    edit(syn / "resumes" / "ex2_r3.meta.json", lambda d: d.pop("dev_only"))
    extra = read(syn / "resumes" / "ex2_r2.meta.json")
    write(syn / "resumes" / "ex2_r9.meta.json", {**extra, "id": "ex2_r9"})
    assert any("ex2_r9.meta.json: document is not in any split" in w for w in warnings_of(syn))


def test_manual_split_protections_still_apply(syn: Path) -> None:
    edit(syn / "resumes" / "ex2_r3.meta.json", lambda d: d.update(group_id="g_ex2_r1"))
    assert any("has documents in both dev and test" in e for e in errors_of(syn))


# --------------------------------------------------------------------------- #
# 3. Extracted-text snapshots
# --------------------------------------------------------------------------- #
def test_example_documents_are_snapshotted_and_frozen() -> None:
    dataset, report = ds.load_dataset(V2)
    assert report.ok and dataset is not None
    assert dataset.snapshotted == set(dataset.documents) and not dataset.drift
    snapshot = read(snapshots.snapshot_path(V2, "resumes", "ex2_r3"))
    assert snapshot["extractor"]["tesseract"] == "not used"
    assert snapshot["extractor"]["extractor_code_sha256"] == snapshots.extractor_code_sha256()


def _drift(monkeypatch: pytest.MonkeyPatch, target: str) -> None:
    original = ds.extract_text

    def changed(root: Path, folder: str, document: str) -> str:
        text = original(root, folder, document)
        return text.replace("Python", "Pyth0n") if document.startswith(target) else text
    monkeypatch.setattr(ds, "extract_text", changed)
    monkeypatch.setattr(snapshots, "tesseract_version", lambda: "6.0.0-simulated")


def test_extraction_drift_is_an_error_by_default(syn: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = snapshots.snapshot_path(syn, "resumes", "ex2_r1")
    edit(snapshot, lambda d: d["extractor"].update(tesseract="5.3.0"))  # recorded under an older Tesseract
    recorded = read(snapshot)["extractor"]
    _drift(monkeypatch, "ex2_r1")
    monkeypatch.setattr(snapshots, "extractor_environment",
                        lambda document: {**recorded, "tesseract": "6.0.0-simulated"})
    errors = errors_of(syn)
    assert any("ex2_r1.txt: extraction drift" in e and "tesseract 5.3.0 -> 6.0.0-simulated" in e for e in errors)


def test_snapshot_mode_evaluates_on_pinned_text(syn: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pinned = read(snapshots.snapshot_path(syn, "resumes", "ex2_r1"))["text"]
    _drift(monkeypatch, "ex2_r1")
    dataset, report = ds.load_dataset(syn, text_source="snapshot")
    assert report.ok, report.errors
    assert dataset is not None and dataset.texts[("resumes", "ex2_r1")] == pinned
    assert any("evaluating on the snapshot text" in w for w in report.warnings)
    result = evaluate(dataset, "dev")
    assert result["meta"]["text"] == {"source": "snapshot", "documents": 3, "from_snapshot": 3,
                                      "extraction_drift": ["resumes/ex2_r1"]}
    assert any("do not reflect the current PDF/OCR" in n for n in result["meta"]["limitations"])
    assert "extraction drift: resumes/ex2_r1" in render_markdown(result)
    with pytest.raises(ValueError):
        ds.load_dataset(syn, text_source="cache")


def test_changed_document_and_edited_snapshot_are_errors(syn: Path) -> None:
    path = snapshots.snapshot_path(syn, "jobs", "ex2_j1")
    edit(path, lambda d: d.update(text=d["text"] + "x"))
    assert any("snapshot text was edited" in e for e in errors_of(syn))
    shutil.copy(snapshots.snapshot_path(V2, "jobs", "ex2_j1"), path)  # snapshot of the unmodified example text
    assert any("document file changed after its text was snapshotted" in e for e in errors_of(syn))


def test_extraction_failure_falls_back_to_snapshot(syn: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(root: Path, folder: str, document: str) -> str:
        raise RuntimeError("tesseract missing")
    monkeypatch.setattr(ds, "extract_text", broken)
    dataset, report = ds.load_dataset(syn)
    assert report.ok, report.errors
    assert dataset is not None and len(dataset.texts) == 5
    assert any("using the snapshot text, extraction drift unchecked" in w for w in report.warnings)


def test_frozen_checksum_covers_snapshots(syn: Path) -> None:
    assert cli.main(["freeze-test", str(syn)]) == 0
    edit(snapshots.snapshot_path(syn, "resumes", "ex2_r3"), lambda d: d.update(created_on="2026-01-01"))
    assert any("checksum mismatch" in e for e in errors_of(syn))


def test_freeze_requires_snapshots(syn: Path) -> None:
    snapshots.snapshot_path(syn, "jobs", "ex2_j2").unlink()
    assert cli.main(["freeze-test", str(syn)]) == 2
    assert read(syn / "manifest.json")["splits"]["test"]["frozen"] is False
    assert any("have no text snapshot" in w for w in warnings_of(syn))


def test_snapshot_cli(syn: Path) -> None:
    shutil.rmtree(syn / snapshots.SNAPSHOT_DIR)
    assert cli.main(["snapshot-text", str(syn), "resumes/ex2_r1"]) == 0
    assert sorted(p.stem for p in (syn / "snapshots" / "resumes").glob("*.json")) == ["ex2_r1"]
    assert cli.main(["snapshot-text", str(syn)]) == 0
    assert len(list((syn / "snapshots").glob("*/*.json"))) == 5
    logged = [e for e in audit.read(syn / audit.AUDIT_FILE) if e["action"] == "snapshot_text"]
    assert len(logged) == 5
    before = snapshots.snapshot_path(syn, "jobs", "ex2_j1").read_bytes()
    (syn / "jobs" / "ex2_j1.txt").write_text((syn / "jobs" / "ex2_j1.txt").read_text() + "Changed.\n")
    assert cli.main(["snapshot-text", str(syn)]) == 0
    assert snapshots.snapshot_path(syn, "jobs", "ex2_j1").read_bytes() == before  # never silently overwritten
    assert cli.main(["snapshot-text", str(syn), "--update"]) == 2
    assert cli.main(["snapshot-text", str(syn), "jobs/ex2_j1", "--update", "--by", "adj01",
                     "--reason", "posting text corrected before annotation"]) == 0
    last = audit.read(syn / audit.AUDIT_FILE)[-1]
    assert last["id"] == "ex2_j1" and last["previous_text_sha256"] and last["by"] == "adj01"
    assert cli.main(["snapshot-text", str(syn), "resumes/nope"]) == 2


def test_snapshot_cli_refuses_frozen_test_documents(syn: Path) -> None:
    assert cli.main(["freeze-test", str(syn)]) == 0
    assert cli.main(["snapshot-text", str(syn), "resumes/ex2_r3", "--update", "--by", "adj01",
                     "--reason", "attempted update of a frozen document"]) == 1
    assert errors_of(syn) == []


def test_v1_reads_without_snapshots() -> None:
    dataset, report = ds.load_dataset(V1)
    assert report.ok and dataset is not None and dataset.schema_version == "1.0"
    assert not dataset.snapshotted and not any("snapshot" in w for w in report.warnings)
    assert ds.test_split_checksum(dataset) == read(V1 / "manifest.json")["splits"]["test"]["sha256"]


# --------------------------------------------------------------------------- #
# 4. Audit-log truncation and rewriting
# --------------------------------------------------------------------------- #
def _rewrite(path: Path, entries: list[dict[str, Any]]) -> None:
    """Rewrite a log consistently (valid chain), as a careful tamperer would."""
    previous = audit.GENESIS
    lines = []
    for index, entry in enumerate(entries):
        entry = {k: v for k, v in entry.items() if k not in ("hash", "mac", "key_id")}
        entry.update(seq=index, prev=previous)
        entry["hash"] = audit._entry_hash(entry)
        previous = entry["hash"]
        lines.append(json.dumps(entry, sort_keys=True))
    path.write_text("".join(line + "\n" for line in lines))


def test_anchor_detects_truncation_and_rewrite(syn: Path, tmp_path: Path) -> None:
    log = syn / audit.AUDIT_FILE
    assert cli.main(["freeze-test", str(syn)]) == 0
    anchor = tmp_path / "anchor.json"
    assert cli.main(["audit-anchor", str(syn), "--out", str(anchor)]) == 0
    assert cli.main(["audit-anchor", str(syn), "--out", str(syn / "anchor.json")]) == 2  # inside the dataset
    assert errors_of(syn, anchors=(anchor,)) == []
    entries = audit.read(log)
    _rewrite(log, entries[:-1])
    assert audit.verify(log) == []  # the chain alone cannot see it
    assert any("was truncated" in e for e in errors_of(syn, anchors=(anchor,)))
    entries[-1]["sha256"] = "0" * 64
    _rewrite(log, entries)
    assert any("was rewritten" in e for e in errors_of(syn, anchors=(anchor,)))


def test_run_logs_and_dataset_log_anchor_each_other(syn: Path, tmp_path: Path) -> None:
    out = tmp_path / "reports"
    assert cli.main(["run", str(syn), "--split", "dev", "--out", str(out)]) == 0
    assert cli.main(["run", str(syn), "--split", "dev", "--out", str(out)]) == 0
    runs, log = out / audit.RUN_LOG_FILE, syn / audit.AUDIT_FILE
    recorded = [e for e in audit.read(log) if e["action"] == audit.RUN]
    assert len(recorded) == 2 and recorded[0]["run_log"] == str(runs)
    assert audit.read(runs)[1]["dataset_audit_head"] == {"seq": recorded[1]["seq"], "hash": recorded[1]["hash"]}
    assert errors_of(syn) == []
    # hiding the second run from the run log
    original_runs = runs.read_text()
    _rewrite(runs, audit.read(runs)[:1])
    assert any("runs.jsonl was truncated" in e for e in errors_of(syn))
    runs.write_text(original_runs)
    # truncating the dataset audit log (removing the second run's record)
    _rewrite(log, audit.read(log)[:1])
    assert any("audit.jsonl was truncated" in e for e in errors_of(syn))


def test_test_run_numbering_survives_a_new_reports_folder(syn: Path, tmp_path: Path) -> None:
    assert cli.main(["freeze-test", str(syn)]) == 0
    run = ["run", str(syn), "--split", "test", "--use-test-split", "--purpose", "milestone", "--authorized-by", "own01"]
    assert cli.main(run + ["--out", str(tmp_path / "a")]) == 0
    assert cli.main(run + ["--out", str(tmp_path / "b")]) == 2  # a fresh folder does not refill the budget
    assert cli.main(["authorize-test-run", str(syn), "--by", "own01", "--reason", "second pre-registered milestone"]) == 0
    assert cli.main(run + ["--out", str(tmp_path / "b")]) == 0
    numbers = [e["test_run_number"] for e in audit.read(syn / audit.AUDIT_FILE) if e["action"] == audit.RUN]
    assert numbers == [1, 2]
    assert audit.read(tmp_path / "b" / audit.RUN_LOG_FILE)[0]["test_run_number"] == 2


def test_illustrative_runs_do_not_write_into_the_example(tmp_path: Path) -> None:
    before = (V2 / audit.AUDIT_FILE).read_bytes()
    assert cli.main(["run", str(V2), "--split", "dev", "--out", str(tmp_path / "r")]) == 0
    assert (V2 / audit.AUDIT_FILE).read_bytes() == before
    assert audit.read(tmp_path / "r" / audit.RUN_LOG_FILE)[0]["dataset_audit_head"] is None


def test_mac_key_detects_consistent_rewrite(syn: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    key_file = tmp_path / "keys" / "audit.key"
    assert cli.main(["audit-key", "--out", str(key_file)]) == 0
    assert cli.main(["audit-key", "--out", str(key_file)]) == 2  # never overwritten
    assert cli.main(["audit-key", "--out", str(ROOT / "eval" / "data" / "k.key")]) == 2  # inside the repository
    assert not (ROOT / "eval" / "data" / "k.key").exists()
    monkeypatch.setenv(audit.KEY_ENV, str(key_file))
    assert cli.main(["freeze-test", str(syn)]) == 0
    log = syn / audit.AUDIT_FILE
    assert all("mac" in e for e in audit.read(log))
    assert errors_of(syn) == []
    entries = audit.read(log)
    entries[-1]["resumes"] = 99
    _rewrite(log, entries)  # valid chain, MACs dropped
    assert any("no entry is authenticated" in w for w in warnings_of(syn))
    # a forged MAC is rejected
    forged = audit.read(log)
    forged[-1].update(key_id=audit.key_id(audit.load_key()), mac="0" * 64)  # type: ignore[arg-type]
    log.write_text("".join(json.dumps(e, sort_keys=True) + "\n" for e in forged))
    assert any("invalid MAC" in e for e in errors_of(syn))


def test_authenticated_log_cannot_be_extended_without_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    key_file = tmp_path / "k" / "audit.key"
    audit.create_key(key_file)
    log = tmp_path / "log" / audit.AUDIT_FILE
    audit.append(log, "a", key=audit.load_key(key_file))
    with pytest.raises(audit.AuditError, match="authenticated"):
        audit.append(log, "b")
    errors, warnings = audit.verify_report(log)
    assert errors == [] and any("not checked" in w for w in warnings)
    with log.open("a") as handle:  # an unauthenticated entry appended by hand
        entry = {"seq": 1, "action": "b", "prev": audit.read(log)[0]["hash"], "timestamp": "x"}
        entry["hash"] = audit._entry_hash(entry)
        handle.write(json.dumps(entry) + "\n")
    assert any("has no MAC although earlier entries do" in e for e in audit.verify(log))
    with pytest.raises(audit.AuditError):
        audit.load_key(ROOT / "README.md")


def test_partial_last_line_is_reported(syn: Path) -> None:
    assert cli.main(["freeze-test", str(syn)]) == 0
    log = syn / audit.AUDIT_FILE
    log.write_text(log.read_text()[:-20])
    assert any("truncated or corrupted" in e for e in errors_of(syn))


# --------------------------------------------------------------------------- #
# 5. Provisional rules and the decision register
# --------------------------------------------------------------------------- #
def test_every_provisional_rule_names_a_registered_decision() -> None:
    guidelines = (ROOT / "eval" / "guidelines.md").read_text()
    register = decisions.register()
    ids = set(re.findall(r"provisional\W{1,3}(D\d+[a-z]?)\b", guidelines, flags=re.IGNORECASE))
    assert {"D1", "D6", "D7a", "D7b", "D7c", "D7d", "D7e", "D7f", "D7g", "D7h", "D7i", "D7j",
            "D8", "D15", "D16", "D18", "D19"} <= ids
    assert ids <= set(register)
    # no marker without an id
    assert not re.search(r"\(provisional\)", guidelines, flags=re.IGNORECASE)


def test_register_statuses_are_explicit() -> None:
    register = decisions.register()
    assert {f"D{i}" for i in (1, 2, 3, 4, 5, 6, 8, 9, 12, 13)} <= set(register)
    for decision, status in register.items():
        assert re.match(r"^(Pending|Approved \d{4}-\d{2}-\d{2} \(\w+\)|Rejected \d{4}-\d{2}-\d{2} \(\w+\).*)$",
                        status), (decision, status)


def test_pending_decisions_parse_and_are_reported(tmp_path: Path, syn: Path) -> None:
    register = tmp_path / "DECISIONS.md"
    register.write_text("| ID | Decision | Default | Where | Status |\n| --- | --- | --- | --- | --- |\n"
                        "| D1 | a | b | c | Pending |\n| D2 | a | b | c | Approved 2026-11-07 (own01) |\n"
                        "| D3 | a | b | c | Rejected 2026-11-07 (own01): other |\n")
    assert decisions.pending(register) == ["D1"]
    assert decisions.pending(tmp_path / "missing.md") == []
    dataset, _ = ds.load_dataset(syn)
    notes = evaluate(dataset, "dev")["meta"]["limitations"]  # type: ignore[arg-type]
    assert any("provisional rules awaiting project-owner approval" in n and "D7a" in n for n in notes)
