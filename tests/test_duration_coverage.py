"""Duration coverage reporting (D16) and erratum E1 (owner implementation direction of 2026-11-10, Q5).

``duration_minutes`` is optional under every guidelines version; reports state its coverage as
supplementary metadata that no score, metric, agreement figure or acceptance decision uses.
D16 stays Pending. All datasets are temporary copies of the committed FICTIONAL v2 example: the
tests only set or remove the duration field of existing fixture records. No labels are generated.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_evaluation_v2 import edit, errors_of, make_synthetic, read, rehash_records  # noqa: E402
from test_guidelines_v21 import V21_SHA256  # noqa: E402

from scripts import evaluate as cli  # noqa: E402
from scripts.evaluation import agreement, audit, decisions, durations  # noqa: E402
from scripts.evaluation import dataset as ds  # noqa: E402
from scripts.evaluation.harness import evaluate  # noqa: E402
from scripts.evaluation.records import file_sha256, rating_sha256  # noqa: E402
from scripts.evaluation.report import render_markdown  # noqa: E402

EVAL = ROOT / "eval"
V1 = EVAL / "examples" / "illustrative"
CATEGORIES = ("individual_annotations", "pair_ratings", "adjudications")
#: The sentence of the preserved guidelines 2.1 that erratum E1 supersedes.
SUPERSEDED = "Import and validation refuse a submitted 2.1 record without it."
ABSENT = object()


@pytest.fixture(autouse=True)
def no_audit_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(audit.KEY_ENV, raising=False)


@pytest.fixture()
def syn(tmp_path: Path) -> Path:
    """A synthetic copy at guidelines 2.1 whose 2.0 records stay valid."""
    root = make_synthetic(tmp_path / "syn")
    edit(root / "manifest.json", lambda d: d.update(guidelines_version="2.1", accepted_guidelines_versions=["2.0"]))
    return root


# --------------------------------------------------------------------------- #
# Helpers: set the duration of every record of one category
# --------------------------------------------------------------------------- #
def _put(target: dict[str, Any], value: Any) -> None:
    target.pop("duration_minutes", None)
    if value is not ABSENT:
        target["duration_minutes"] = value


def _recite(root: Path) -> None:
    """Point the pair adjudications at the current hashes of every rater's entries."""
    hashes = {(rater.stem, r["resume_id"], r["job_id"]): rating_sha256(rater.stem, r)
              for rater in root.glob("ratings/*.json") for r in read(rater)["ratings"]}
    edit(root / "adjudicated" / "pairs.json", lambda d: [s.update(sha256=hashes[(s["rater"], o["resume_id"], o["job_id"])])
                                                         for o in d for s in o["sources"]])


def _apply(root: Path, category: str, values: Callable[[int], Any]) -> list[Any]:
    """Give the i-th record of ``category`` (in a fixed order) the duration ``values(i)``; return them in order."""
    given: list[Any] = []

    def take() -> Any:
        given.append(values(len(given)))
        return given[-1]

    if category == "individual_annotations":
        for path in sorted(root.glob("annotations/*/*/*.json")):
            edit(path, lambda d: _put(d["record"], take()))
        rehash_records(root)
    elif category == "pair_ratings":
        for path in sorted(root.glob("ratings/*.json")):
            edit(path, lambda d: [_put(r, take()) for r in d["ratings"]])
        _recite(root)
    else:
        for path in sorted(root.glob("adjudicated/*/*.json")):
            edit(path, lambda d: _put(d["record"], take()))
        edit(root / "adjudicated" / "pairs.json", lambda d: [_put(o, take()) for o in d])
    return given


def _both_splits(root: Path) -> dict[str, dict[str, Any]]:
    """Coverage added up over the dev and test splits (every record is in exactly one)."""
    dataset, report = ds.load_dataset(root)
    assert dataset is not None
    totals: dict[str, dict[str, Any]] = {}
    for split in ("dev", "test"):
        result = durations.coverage(dataset, split)
        for category in CATEGORIES:
            for key in ("eligible", "recorded", "missing", "omitted", "explicit_null"):
                totals.setdefault(category, {}).setdefault(key, 0)
                totals[category][key] += result[category][key]
    return totals


def _expected(values: list[Any]) -> dict[str, int]:
    omitted = sum(v is ABSENT for v in values)
    null = sum(v is None for v in values)
    return {"eligible": len(values), "recorded": len(values) - omitted - null, "missing": omitted + null,
            "omitted": omitted, "explicit_null": null}


# --------------------------------------------------------------------------- #
# The calculation
# --------------------------------------------------------------------------- #
def test_summary_counts_recorded_omitted_and_null_separately() -> None:
    entries = [("2.1", {"duration_minutes": 30}), ("2.1", {}), ("2.1", {"duration_minutes": None}),
               ("2.0", {"duration_minutes": 480}), ("2.0", {})]
    summary = durations.summarize(entries)
    assert {k: summary[k] for k in ("eligible", "recorded", "missing", "omitted", "explicit_null", "excluded_invalid")} \
        == {"eligible": 5, "recorded": 2, "missing": 3, "omitted": 2, "explicit_null": 1, "excluded_invalid": 0}
    assert summary["coverage_percent"] == 40.0
    assert list(summary["by_guidelines_version"]) == ["2.0", "2.1"]
    # the version breakdown reconciles with the totals
    for key in ("eligible", "recorded", "missing", "omitted", "explicit_null"):
        assert sum(v[key] for v in summary["by_guidelines_version"].values()) == summary[key], key
    assert summary["by_guidelines_version"]["2.1"]["coverage_percent"] == 33.33


@pytest.mark.parametrize("value, state", [(30, "recorded"), (1, "recorded"), (480, "recorded"), (ABSENT, "omitted"),
                                          (None, "explicit_null"), (0, "invalid"), (-1, "invalid"), (481, "invalid"),
                                          (2.5, "invalid"), ("30", "invalid"), (True, "invalid")])
def test_state_of_one_value(value: Any, state: str) -> None:
    item: dict[str, Any] = {}
    _put(item, value)
    assert durations.state(item) == state


def test_invalid_values_never_count_as_recorded_or_eligible() -> None:
    summary = durations.summarize([("2.1", {"duration_minutes": 0}), ("2.1", {"duration_minutes": 20}),
                                   ("2.1", {"duration_minutes": -5}), ("2.1", {})])
    assert (summary["eligible"], summary["recorded"], summary["missing"], summary["excluded_invalid"]) == (2, 1, 1, 2)
    assert summary["coverage_percent"] == 50.0


def test_an_empty_category_has_no_percentage() -> None:
    assert durations.summarize([]) == {"eligible": 0, "recorded": 0, "missing": 0, "omitted": 0, "explicit_null": 0,
                                       "coverage_percent": None, "excluded_invalid": 0, "by_guidelines_version": {}}


# --------------------------------------------------------------------------- #
# Per category, from real (fictional) records
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize("pattern", ["recorded", "omitted", "null", "mixed"])
def test_category_coverage(syn: Path, category: str, pattern: str) -> None:
    values = {"recorded": lambda i: 10 + i, "omitted": lambda i: ABSENT, "null": lambda i: None,
              "mixed": lambda i: (25, ABSENT, None)[i % 3]}[pattern]
    given = _apply(syn, category, values)
    assert given and errors_of(syn) == []
    totals = _both_splits(syn)
    assert totals[category] == _expected(given)
    for other in set(CATEGORIES) - {category}:  # the other categories are untouched (all omitted)
        assert totals[other]["omitted"] == totals[other]["eligible"] > 0
    # stored exactly as given: nothing is backfilled or turned into 0
    if category == "individual_annotations":
        stored = [read(p)["record"].get("duration_minutes", ABSENT) for p in sorted(syn.glob("annotations/*/*/*.json"))]
        assert [s is v if v is ABSENT or v is None else s == v for s, v in zip(stored, given)] == [True] * len(given)


def test_coverage_percentage_per_split(syn: Path) -> None:
    _apply(syn, "individual_annotations", lambda i: (40, ABSENT, None)[i % 3])
    dataset, _ = ds.load_dataset(syn)
    for split in ("dev", "test"):
        c = durations.coverage(dataset, split)["individual_annotations"]  # type: ignore[arg-type]
        assert c["eligible"] == c["recorded"] + c["omitted"] + c["explicit_null"]
        assert c["coverage_percent"] == (round(100 * c["recorded"] / c["eligible"], 2) if c["eligible"] else None)
        for key in ("eligible", "recorded", "omitted", "explicit_null"):
            assert sum(v[key] for v in c["by_guidelines_version"].values()) == c[key]


def test_versions_are_broken_down_without_changing_the_totals(syn: Path) -> None:
    path = sorted(syn.glob("annotations/*/*/*.json"))[0]
    edit(path, lambda d: d["record"].update(guidelines_version="2.1", duration_minutes=15))
    rehash_records(syn)
    adjudicated = syn / "adjudicated" / path.parts[-2] / path.name
    if adjudicated.exists():  # its sources changed, but it stays a 2.0 record: no disagreement log needed
        assert read(adjudicated)["record"]["guidelines_version"] == "2.0"
    assert errors_of(syn) == []
    dataset, _ = ds.load_dataset(syn)
    split = dataset.split_of(path.parts[-2], path.stem)  # type: ignore[union-attr]
    c = durations.coverage(dataset, split)["individual_annotations"]  # type: ignore[arg-type]
    assert c["by_guidelines_version"]["2.1"] == {"eligible": 1, "recorded": 1, "missing": 0, "omitted": 0,
                                                 "explicit_null": 0, "coverage_percent": 100.0, "excluded_invalid": 0}
    assert c["by_guidelines_version"]["2.0"]["eligible"] + 1 == c["eligible"]


@pytest.mark.parametrize("category", CATEGORIES)
def test_invalid_records_are_not_eligible_and_zero_is_never_recorded(syn: Path, category: str) -> None:
    _apply(syn, category, lambda i: 20)
    before = _both_splits(syn)[category]
    assert before["recorded"] == before["eligible"] > 0
    # one zero: validation rejects the record (ratings and pair adjudications: the whole file)
    if category == "individual_annotations":
        target = sorted(syn.glob("annotations/*/*/*.json"))[0]
        edit(target, lambda d: d["record"].update(duration_minutes=0))
        rehash_records(syn)
        dropped = 1
    elif category == "pair_ratings":
        target = sorted(syn.glob("ratings/*.json"))[0]
        edit(target, lambda d: d["ratings"][0].update(duration_minutes=0))
        dropped = len(read(target)["ratings"])
    else:
        target = syn / "adjudicated" / "pairs.json"
        edit(target, lambda d: d[0].update(duration_minutes=0))
        dropped = len(read(target))
    assert any(target.relative_to(syn).as_posix() in e for e in errors_of(syn))
    after = _both_splits(syn)[category]
    assert after["eligible"] == before["eligible"] - dropped
    assert after["recorded"] == after["eligible"]  # the zero is in neither the numerator nor the denominator


def test_empty_categories_are_reported_as_not_applicable() -> None:
    dataset, report = ds.load_dataset(V1)  # schema 1.0: no individual records, ratings files or adjudications
    assert report.ok
    result = evaluate(dataset, "dev")  # type: ignore[arg-type]
    for category in CATEGORIES:
        assert result["duration_coverage"][category]["eligible"] == 0
        assert result["duration_coverage"][category]["coverage_percent"] is None
    section = render_markdown(result).split("## Duration coverage (supplementary metadata)", 1)[1]
    assert "| **Individual annotations** | 0 | 0 | 0 | 0 | 0 | n/a |" in section


# --------------------------------------------------------------------------- #
# Report outputs
# --------------------------------------------------------------------------- #
def test_json_and_markdown_reports_carry_the_coverage(syn: Path, tmp_path: Path) -> None:
    given = _apply(syn, "individual_annotations", lambda i: (25, ABSENT, None)[i % 3])
    assert given
    out = tmp_path / "reports"
    assert cli.main(["run", str(syn), "--split", "dev", "--out", str(out)]) == 0
    (json_path,) = out.glob("dev_*.json")
    report = json.loads(json_path.read_text())
    coverage = report["duration_coverage"]
    assert coverage["split"] == "dev" and "Supplementary metadata" in coverage["note"] and "D16" in coverage["note"]
    c = coverage["individual_annotations"]
    markdown = json_path.with_suffix(".md").read_text()
    section = markdown.split("## Duration coverage (supplementary metadata)", 1)[1].split("## Error analysis", 1)[0]
    percent = "n/a" if c["coverage_percent"] is None else f"{c['coverage_percent']:.2f} %"
    assert (f"| **Individual annotations** | {c['eligible']} | {c['recorded']} | {c['missing']} | {c['omitted']} | "
            f"{c['explicit_null']} | {percent} |") in section
    assert "not used in any ATS score, metric, agreement figure, ranking or acceptance decision" in section
    for label in ("**Pair ratings**", "**Adjudications**", "Individual annotations, guidelines 2.0"):
        assert f"| {label} |" in section
    # the section sits apart from the metrics: after agreement, before the error analysis
    assert markdown.index("## Relevance") < markdown.index("## Duration coverage") < markdown.index("## Error analysis")


# --------------------------------------------------------------------------- #
# Invariance: duration never changes a score, metric, agreement figure or outcome
# --------------------------------------------------------------------------- #
def _outcomes(root: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    dataset, report = ds.load_dataset(root)
    assert report.ok, report.errors
    run = evaluate(dataset, "dev")  # type: ignore[arg-type]
    decided = {k: run["meta"][k] for k in ("evidence_level", "banner", "limitations", "counts", "excluded")}
    sections = {k: v for k, v in run.items() if k not in ("meta", "duration_coverage")}
    return agreement.compute(dataset), sections, decided


def test_adding_or_removing_durations_changes_no_result(syn: Path) -> None:
    baseline = _outcomes(syn)
    for category in CATEGORIES:
        _apply(syn, category, lambda i: 5 + i)
    with_durations = _outcomes(syn)
    for category in CATEGORIES:
        _apply(syn, category, lambda i: (None, ABSENT)[i % 2])
    without = _outcomes(syn)
    assert with_durations == baseline and without == baseline
    agreement_result, sections, decided = baseline
    assert sections["relevance"]["scores"]  # ATS relevance scores were compared, not an empty section
    assert {"resume_skills", "job_skills", "education", "experience", "relevance", "agreement", "errors"} <= set(sections)


# --------------------------------------------------------------------------- #
# Erratum E1 and the preserved guidelines 2.1
# --------------------------------------------------------------------------- #
def test_erratum_supersedes_the_v21_sentence_without_editing_it() -> None:
    errata = (EVAL / "ERRATA.md").read_text(encoding="utf-8")
    v21 = (EVAL / "guidelines-v2.1.md").read_text(encoding="utf-8")
    assert file_sha256(EVAL / "guidelines-v2.1.md") == V21_SHA256 == \
        "13d8a259678426a14fc881cbdee231511c3021a0ff5d93f52b5d7f513a970f6b"
    assert SUPERSEDED in " ".join(v21.split())  # the historical sentence is still there, unchanged
    assert f"> {SUPERSEDED}" in errata and V21_SHA256 in errata
    assert "## E1. `duration_minutes` is optional (2026-11-10)" in errata
    assert "**Effective:** 2026-11-10" in errata and "the erratum takes precedence" in errata
    for rule in ("including 2.1", "omitted field and an explicit `null` are both accepted",
                 "does not invalidate an otherwise valid submission", "preserved exactly as submitted",
                 "Zero stays invalid", "never stands for a missing", "not backfilled",
                 "**not a formal approval of\n  D16**: D16 remains `Pending`"):
        assert rule in errata, rule


def test_current_documents_point_to_the_erratum() -> None:
    guidelines = (EVAL / "guidelines.md").read_text(encoding="utf-8")
    readme = (EVAL / "README.md").read_text(encoding="utf-8")
    register = (EVAL / "DECISIONS.md").read_text(encoding="utf-8")
    assert "[`ERRATA.md`](ERRATA.md)" in guidelines.split("\n## 0.", 1)[0]  # the guidelines entry point
    assert "take precedence over the\npreserved text" in guidelines.split("\n## 0.", 1)[0]
    assert "ERRATA.md" in readme.split("```", 2)[1]  # the folder listing
    assert "Erratum E1 in [`ERRATA.md`](ERRATA.md) supersedes" in readme
    assert "Erratum E1 in [`ERRATA.md`](ERRATA.md)" in register


def test_d16_stays_pending() -> None:
    register = decisions.register()
    assert register["D16"] == "Pending" and "D16" in decisions.pending()
    assert len(register) == 38
    assert {d for d, s in register.items() if s.startswith("Approved")} == {"D17", "D23"}
