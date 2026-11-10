"""Phase 5.2B closure: held-out test-run policy, per-folder stratification, near-duplicate evidence.

All datasets are temporary copies of committed FICTIONAL examples.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_evaluation_v2 import edit, make_synthetic, read  # noqa: E402

from scripts import evaluate as cli  # noqa: E402
from scripts.evaluation import audit, heldout  # noqa: E402
from scripts.evaluation import dataset as ds  # noqa: E402
from scripts.evaluation.harness import EvaluationRefused, evaluate  # noqa: E402
from scripts.evaluation import duplicates as dup  # noqa: E402
from scripts.evaluation import splitting as sp  # noqa: E402

V2 = ROOT / "eval" / "examples" / "illustrative-v2"
NEAR_DUPLICATES = ROOT / "tests" / "fixtures" / "near_duplicate_pairs.json"


@pytest.fixture(autouse=True)
def no_audit_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(audit.KEY_ENV, raising=False)


@pytest.fixture()
def frozen(tmp_path: Path) -> Path:
    root = make_synthetic(tmp_path / "syn")
    assert cli.main(["freeze-test", str(root)]) == 0
    return root


def test_run(root: Path, out: Path, *extra: str) -> int:
    return cli.main(["run", str(root), "--split", "test", "--use-test-split", "--out", str(out), *extra])


test_run.__test__ = False  # type: ignore[attr-defined]


# --------------------------------------------------------------------------- #
# A. Held-out test-run policy
# --------------------------------------------------------------------------- #
def test_held_out_run_needs_a_registered_authorizer(frozen: Path, tmp_path: Path) -> None:
    out = tmp_path / "r"
    assert test_run(frozen, out, "--purpose", "baseline") == 2
    assert test_run(frozen, out, "--purpose", "baseline", "--authorized-by", "adj01") == 2  # wrong role
    assert test_run(frozen, out, "--purpose", "baseline", "--authorized-by", "Jane Doe") == 2  # not an id
    assert test_run(frozen, out, "--purpose", "baseline", "--authorized-by", "own99") == 2  # not registered
    assert not out.exists() or not list(out.glob("test_*.json"))
    assert test_run(frozen, out, "--purpose", "baseline", "--authorized-by", "own01") == 0
    entry = [e for e in audit.read(frozen / audit.AUDIT_FILE) if e["action"] == audit.RUN][-1]
    assert (entry["authorized_by"], entry["purpose"], entry["run_in_freeze"], entry["budget_for_freeze"]) == \
        ("own01", "baseline", 1, 1)
    report = sorted(out.glob("test_*.md"))[-1].read_text()
    assert "Run 1 of 1 allowed for this freeze" in report and "`own01`" in report


def test_budget_is_enforced_and_grants_are_logged(frozen: Path, tmp_path: Path) -> None:
    run = ("--purpose", "milestone", "--authorized-by", "own01")
    assert test_run(frozen, tmp_path / "a", *run) == 0
    assert test_run(frozen, tmp_path / "a", *run) == 2
    grant = ["authorize-test-run", str(frozen), "--by", "own01"]
    assert cli.main(grant + ["--reason", "too short"]) == 2
    assert cli.main(["authorize-test-run", str(frozen), "--by", "adj01", "--reason", "a reason that is long enough"]) == 2
    assert cli.main(grant + ["--reason", "second pre-registered milestone", "--runs", "9"]) == 2
    assert cli.main(grant + ["--reason", "second pre-registered milestone"]) == 0
    last = audit.read(frozen / audit.AUDIT_FILE)[-1]
    assert (last["action"], last["by"], last["runs"]) == (heldout.GRANT, "own01", 1)
    assert test_run(frozen, tmp_path / "b", *run) == 0
    assert test_run(frozen, tmp_path / "c", *run) == 2  # budget used again; new folder does not help
    dataset, _ = ds.load_dataset(frozen)
    assert heldout.budget(dataset) == heldout.Budget(used=2, allowed=2, freeze_seq=0)  # type: ignore[arg-type]


def test_manifest_budget_and_new_freeze(frozen: Path, tmp_path: Path) -> None:
    edit(frozen / "manifest.json", lambda d: d.update(test_policy={"max_runs_per_freeze": 2}))
    run = ("--purpose", "milestone", "--authorized-by", "own01")
    assert test_run(frozen, tmp_path / "r", *run) == 0
    assert test_run(frozen, tmp_path / "r", *run) == 0
    assert test_run(frozen, tmp_path / "r", *run) == 2
    checksum = read(frozen / "manifest.json")["splits"]["test"]["sha256"]
    assert cli.main(["reset-test-freeze", str(frozen), "--by", "adj01", "--reason",
                     "documented annotation error in ex2_r3", "--confirm-checksum", checksum]) == 0
    assert cli.main(["freeze-test", str(frozen)]) == 0
    assert test_run(frozen, tmp_path / "r", *run) == 0  # a recorded reset and re-freeze start a new budget
    edit(frozen / "manifest.json", lambda d: d.update(test_policy={"max_runs_per_freeze": 0}))
    assert any("max_runs_per_freeze" in e for e in ds.load_dataset(frozen)[1].errors)


def test_development_runs_are_unrestricted(frozen: Path, tmp_path: Path) -> None:
    for _ in range(3):
        assert cli.main(["run", str(frozen), "--split", "dev", "--out", str(tmp_path / "dev")]) == 0
    assert test_run(frozen, tmp_path / "t", "--purpose", "first", "--authorized-by", "own01") == 0


def test_illustrative_test_runs_are_not_limited(tmp_path: Path) -> None:
    before = (V2 / audit.AUDIT_FILE).read_bytes()
    for _ in range(2):
        assert test_run(V2, tmp_path / "r", "--purpose", "format demonstration") == 0
    assert (V2 / audit.AUDIT_FILE).read_bytes() == before


def test_grants_refused_for_unfrozen_or_illustrative(tmp_path: Path) -> None:
    root = make_synthetic(tmp_path / "syn")
    assert cli.main(["authorize-test-run", str(root), "--by", "own01", "--reason", "a reason that is long enough"]) == 2
    assert cli.main(["authorize-test-run", str(V2), "--by", "own01", "--reason", "a reason that is long enough"]) == 2


# --------------------------------------------------------------------------- #
# A2. The same policy for direct Python API calls (no bypass through allow_test=True)
# --------------------------------------------------------------------------- #
def _load(root: Path) -> Any:
    dataset, report = ds.load_dataset(root)
    assert report.ok, report.errors
    return dataset


def _test_runs(root: Path) -> list[dict[str, Any]]:
    return [e for e in audit.read(root / audit.AUDIT_FILE) if e["action"] == audit.RUN and e["split"] == "test"]


def test_api_cannot_bypass_the_policy_with_allow_test(frozen: Path) -> None:
    dataset = _load(frozen)
    with pytest.raises(EvaluationRefused, match="held out"):
        evaluate(dataset, "test")
    for kwargs, why in (({}, "purpose"), ({"purpose": "baseline"}, "authorized-by"),
                        ({"purpose": "baseline", "authorized_by": "adj01"}, "test_authorizer role"),
                        ({"purpose": "baseline", "authorized_by": "own99"}, "test_authorizer role")):
        with pytest.raises(EvaluationRefused, match=why):
            evaluate(dataset, "test", allow_test=True, **kwargs)
    assert _test_runs(frozen) == []  # refused attempts consume nothing


def test_api_first_run_recorded_then_limited_then_granted(frozen: Path) -> None:
    dataset = _load(frozen)
    first = evaluate(dataset, "test", allow_test=True, purpose="baseline", authorized_by="own01")
    run = first["meta"]["held_out_run"]
    assert (run["run_in_freeze"], run["budget_for_freeze"], run["test_run_number"]) == (1, 1, 1)
    (entry,) = _test_runs(frozen)
    assert (entry["authorized_by"], entry["purpose"], entry["run_id"], entry["run_log"]) == \
        ("own01", "baseline", run["run_id"], None)
    assert run["dataset_audit_head"] == {"seq": entry["seq"], "hash": entry["hash"]}
    with pytest.raises(EvaluationRefused, match="budget for this freeze is used up"):
        evaluate(dataset, "test", allow_test=True, purpose="second look", authorized_by="own01")
    with pytest.raises(PermissionError):
        heldout.grant(dataset, "own01", "too short")
    heldout.grant(dataset, "own01", "second pre-registered milestone")
    second = evaluate(dataset, "test", allow_test=True, purpose="milestone 2", authorized_by="own01")
    assert (second["meta"]["held_out_run"]["run_in_freeze"], second["meta"]["held_out_run"]["grants_for_freeze"]) == (2, 1)
    log = audit.read(frozen / audit.AUDIT_FILE)
    assert [e["action"] for e in log if e["action"] in (heldout.GRANT, audit.RUN)] == [audit.RUN, heldout.GRANT, audit.RUN]
    assert audit.verify(frozen / audit.AUDIT_FILE) == [] and ds.load_dataset(frozen)[1].ok
    # the result is the same evaluation as before: only the run record was added to meta
    assert {k: v for k, v in second.items() if k != "meta"} == {k: v for k, v in first.items() if k != "meta"}


def test_api_and_cli_share_one_budget(frozen: Path, tmp_path: Path) -> None:
    dataset = _load(frozen)
    evaluate(dataset, "test", allow_test=True, purpose="baseline", authorized_by="own01")
    assert test_run(frozen, tmp_path / "r", "--purpose", "again", "--authorized-by", "own01") == 2
    assert cli.main(["authorize-test-run", str(frozen), "--by", "own01", "--reason", "second pre-registered milestone"]) == 0
    assert test_run(frozen, tmp_path / "r", "--purpose", "milestone 2", "--authorized-by", "own01") == 0
    with pytest.raises(EvaluationRefused, match="used up"):
        evaluate(_load(frozen), "test", allow_test=True, purpose="third", authorized_by="own01")
    numbers = [e["test_run_number"] for e in _test_runs(frozen)]
    assert numbers == [1, 2]
    (cli_run,) = audit.read(tmp_path / "r" / audit.RUN_LOG_FILE)
    assert cli_run["test_run_number"] == 2 and cli_run["run_id"] == _test_runs(frozen)[-1]["run_id"]
    assert ds.load_dataset(frozen)[1].ok  # the cross-anchors between the two logs still verify


def test_api_reset_and_refreeze_start_a_new_budget(frozen: Path) -> None:
    evaluate(_load(frozen), "test", allow_test=True, purpose="baseline", authorized_by="own01")
    with pytest.raises(EvaluationRefused, match="used up"):
        evaluate(_load(frozen), "test", allow_test=True, purpose="again", authorized_by="own01")
    checksum = read(frozen / "manifest.json")["splits"]["test"]["sha256"]
    assert cli.main(["reset-test-freeze", str(frozen), "--by", "adj01", "--reason",
                     "documented annotation error in ex2_r3", "--confirm-checksum", checksum]) == 0
    assert cli.main(["freeze-test", str(frozen)]) == 0  # same content -> same checksum
    assert read(frozen / "manifest.json")["splits"]["test"]["sha256"] == checksum
    run = evaluate(_load(frozen), "test", allow_test=True, purpose="after reset", authorized_by="own01")
    assert (run["meta"]["held_out_run"]["run_in_freeze"], run["meta"]["held_out_run"]["test_run_number"]) == (1, 2)
    with pytest.raises(EvaluationRefused, match="used up"):
        evaluate(_load(frozen), "test", allow_test=True, purpose="again", authorized_by="own01")


def test_api_dev_and_illustrative_unchanged(frozen: Path) -> None:
    before = (frozen / audit.AUDIT_FILE).read_bytes()
    dataset = _load(frozen)
    for _ in range(3):
        assert "held_out_run" not in evaluate(dataset, "dev")["meta"]
    assert (frozen / audit.AUDIT_FILE).read_bytes() == before  # dev API calls record nothing, as before
    v2_log = (V2 / audit.AUDIT_FILE).read_bytes()
    example = _load(V2)
    for _ in range(3):  # illustrative: documented exemption, no authorizer needed, nothing written
        assert evaluate(example, "test", allow_test=True)["meta"]["held_out_run"]["budget_for_freeze"] is None
    assert (V2 / audit.AUDIT_FILE).read_bytes() == v2_log


# --------------------------------------------------------------------------- #
# B. Separate stratification for resumes and jobs
# --------------------------------------------------------------------------- #
def _population(seed: int = 5) -> tuple[list[sp.DocumentInfo], list[tuple[str, str]]]:
    rng = random.Random(seed)
    documents = []
    for persona in range(25):
        family, seniority = rng.choice("abc"), rng.choice("xyz")
        for variant in range(rng.choice((1, 1, 2, 3))):
            documents.append(sp.DocumentInfo("resumes", f"r{persona:02d}{variant}", f"p{persona}",
                                             f"{family}|{seniority}"))
    for job in range(12):
        documents.append(sp.DocumentInfo("jobs", f"j{job:02d}", f"jp{job // 2}", rng.choice("abc")))
    resumes = [d.item_id for d in documents if d.folder == "resumes"]
    pairs = [(resumes[i], f"j{i % 12:02d}") for i in range(0, len(resumes), 9)]
    return documents, pairs


STRATA = {"resumes": ["job_family", "seniority"], "jobs": ["job_family"]}


def test_separate_strata_are_reproducible_and_leak_free() -> None:
    documents, pairs = _population()
    for seed in range(15):
        first = sp.assign_splits(documents, pairs, seed, 0.4, STRATA)
        shuffled = documents[:]
        random.Random(seed).shuffle(shuffled)
        assert sp.assign_splits(shuffled, list(reversed(pairs)), seed, 0.4, STRATA).splits == first.splits
        where = {(f, i): s for s, folders in first.splits.items() for f, ids in folders.items() for i in ids}
        for group in {(d.folder, d.group_id) for d in documents}:
            assert len({where[(d.folder, d.item_id)] for d in documents if (d.folder, d.group_id) == group}) == 1
        for resume, job in pairs:
            assert where[("resumes", resume)] == where[("jobs", job)]
        assert all(first.achieved[c] <= t for c, t in first.targets.items())


def test_cells_are_per_folder_and_totals_follow_the_fraction() -> None:
    documents, _ = _population()
    result = sp.assign_splits(documents, [], 3, 0.4, STRATA)
    assert all(c.startswith("resumes:") and "|" in c or c.startswith("jobs:") and "|" not in c for c in result.targets)
    for folder in sp.FOLDERS:
        n = sum(1 for d in documents if d.folder == folder)
        assert sum(t for c, t in result.targets.items() if c.startswith(f"{folder}:")) == int(0.4 * n + 0.5)


def test_largest_remainder_avoids_undershoot_on_sparse_cells() -> None:
    documents = [sp.DocumentInfo("resumes", f"r{i}", f"g{i}", f"s{i}") for i in range(10)]  # ten 1-document cells
    result = sp.assign_splits(documents, [], 1, 0.4, ["job_family"])
    assert len(result.splits["test"]["resumes"]) == 4  # per-cell rounding would give 0


def test_cli_records_and_revalidates_separate_strata(tmp_path: Path) -> None:
    root = make_synthetic(tmp_path / "syn")

    def clear(d: dict[str, Any]) -> None:
        for split in ("dev", "test"):
            d["splits"][split].update(resumes=[], jobs=[])
    edit(root / "manifest.json", clear)
    base = ["assign-splits", str(root), "--seed", "4", "--test-fraction", "0.4", "--write"]
    assert cli.main(base + ["--stratify-resumes", "job_family,shoe_size"]) == 2
    assert cli.main(base + ["--stratify-resumes", "job_family,seniority", "--stratify-jobs", "job_family"]) == 0
    procedure = read(root / "manifest.json")["split_procedure"]
    assert (procedure["stratify_resumes"], procedure["stratify_jobs"]) == (["job_family", "seniority"], ["job_family"])
    assert ds.load_dataset(root)[1].errors == []
    edit(root / "jobs" / "ex2_j1.meta.json", lambda d: d["metadata"].update(job_family="software"))
    assert any("changed after the seeded split" in w for w in ds.load_dataset(root)[1].warnings)


# --------------------------------------------------------------------------- #
# D. Near-duplicate evidence (does NOT change the threshold; decision D11b)
# --------------------------------------------------------------------------- #
def _scores() -> list[tuple[str, str, float, float]]:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    pairs = json.loads(NEAR_DUPLICATES.read_text())["pairs"]
    texts = sorted({t for p in pairs for t in (p["a"], p["b"])})
    vectorizer = TfidfVectorizer().fit([dup.normalise(t) for t in texts])
    rows = []
    for p in pairs:
        jaccard = dup.jaccard(dup.shingles(p["a"]), dup.shingles(p["b"]))
        a, b = vectorizer.transform([dup.normalise(p["a"])]), vectorizer.transform([dup.normalise(p["b"])])
        rows.append((p["id"], p["label"], jaccard, float(cosine_similarity(a, b)[0, 0])))
    return rows


def _errors(rows: list[tuple[str, str, float, float]], rule: Any) -> tuple[list[str], list[str]]:
    fp = [r[0] for r in rows if r[1] == "distinct" and rule(r)]
    fn = [r[0] for r in rows if r[1] == "duplicate" and not rule(r)]
    return fp, fn


def test_near_duplicate_set_is_fictional_and_balanced() -> None:
    from scripts.evaluation.privacy import scan_text

    pairs = json.loads(NEAR_DUPLICATES.read_text())["pairs"]
    labels = [p["label"] for p in pairs]
    assert labels.count("duplicate") == 12 and labels.count("distinct") == 11
    assert all(not scan_text(t) for p in pairs for t in (p["a"], p["b"]))


def test_current_threshold_versus_audit_proposal() -> None:
    """Records the comparison reported in Phase 5.2B; the threshold itself is unchanged."""
    rows = _scores()
    assert dup.NEAR_DUPLICATE_THRESHOLD == 0.8
    current = _errors(rows, lambda r: r[2] >= dup.NEAR_DUPLICATE_THRESHOLD)
    proposal = _errors(rows, lambda r: r[2] >= 0.5 or r[3] >= 0.8)
    assert current == ([], ["d04", "d05", "d06", "d07", "d08", "d09", "d10", "d12"])
    assert proposal == ([], ["d12"])
    # find_duplicates agrees with the scoring above for the current rule
    for p in json.loads(NEAR_DUPLICATES.read_text())["pairs"]:
        found = dup.find_duplicates("resumes", {("dev", "a"): p["a"], ("test", "b"): p["b"]})
        assert bool(found) == (p["id"] in {"d01", "d02", "d03", "d11"})


# --------------------------------------------------------------------------- #
# Decision register review
# --------------------------------------------------------------------------- #
def test_every_decision_is_reviewed_and_statuses_are_current() -> None:
    from scripts.evaluation import decisions

    text = (ROOT / "eval" / "DECISIONS.md").read_text()
    register = decisions.register()
    assert len(register) == 38  # 27 from 5.2A/5.2B, plus D7i, D7j and D15-D22 (5.2C), plus D23 (added 2026-11-09)
    rows = [line for line in text.splitlines() if line.startswith("| D")]
    for row in rows:
        cells = [c.strip() for c in row.strip("|").split("|")]
        assert cells[4] in ("pilot", "real data", "provisional OK"), row
    for decision in register:
        section = text.split(f"**{decision}.", 1)
        assert len(section) == 2, f"no review paragraph for {decision}"
        paragraph = section[1].split("\n\n**", 1)[0]
        assert "*Controls:*" in paragraph and "*Effect:*" in paragraph and "*Recommend:*" in paragraph, decision
    # nothing approved without the owner: D17 (pilot reference date) was approved explicitly on 2026-11-08
    # and D23 (independent annotator reference accuracy) on 2026-11-09, amended on 2026-11-10;
    # every other decision is pending
    approved = {"D17", "D23"}
    assert {d for d, status in register.items() if status.startswith("Approved")} == approved
    assert register["D17"] == "Approved 2026-11-08 (owner)"
    assert register["D23"] == "Approved 2026-11-10 (owner)"
    assert decisions.pending() == [d for d in register if d not in approved]
    assert all(register[d] == "Pending" for d in register if d not in approved)
