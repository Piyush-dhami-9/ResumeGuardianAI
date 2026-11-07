"""Tests for the evaluation framework (Phase 5.1).

Datasets are temporary copies of the fictional illustrative example, so the
committed example is never modified.
"""

from __future__ import annotations

import json
import shutil
from datetime import date
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import evaluate as cli  # noqa: E402
from scripts.evaluation import dataset as ds  # noqa: E402
from scripts.evaluation import metrics as m  # noqa: E402
from scripts.evaluation.harness import (  # noqa: E402
    EvaluationRefused,
    analyzer_as_of,
    evaluate,
    evidence_level,
)
from scripts.evaluation.report import render_markdown  # noqa: E402

EXAMPLE = ROOT / "eval" / "examples" / "illustrative"


@pytest.fixture()
def copy(tmp_path: Path) -> Path:
    """A writable copy of the illustrative example."""
    target = tmp_path / "dataset"
    shutil.copytree(EXAMPLE, target)
    return target


def edit(path: Path, change: Any) -> None:
    """Apply ``change`` to the JSON at ``path``."""
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data, indent=2))


def errors_of(root: Path) -> list[str]:
    return ds.load_dataset(root)[1].errors


# --------------------------------------------------------------------------- #
# Schemas and the committed example
# --------------------------------------------------------------------------- #
def test_schemas_are_valid_json_schema() -> None:
    for path in (ROOT / "eval" / "schemas").glob("*.schema.json"):
        Draft202012Validator.check_schema(json.loads(path.read_text()))


def test_illustrative_example_validates() -> None:
    dataset, report = ds.load_dataset(EXAMPLE)
    assert report.ok, report.errors
    assert dataset is not None and dataset.manifest["provenance"] == "illustrative"
    assert dataset.manifest["splits"]["test"]["frozen"] is True


def test_example_is_never_presented_as_accuracy() -> None:
    dataset, _ = ds.load_dataset(EXAMPLE)
    assert dataset is not None
    result = evaluate(dataset, "dev")
    assert result["meta"]["evidence_level"] == "illustrative"
    report = render_markdown(result)
    assert "NOT accuracy measurements" in report.splitlines()[2]
    assert json.loads(json.dumps(result)) == result  # JSON-serialisable


# --------------------------------------------------------------------------- #
# Validation errors
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(("folder", "change", "expected"), [
    ("resumes/ex_r1.json", lambda d: d["skills"][0].update(context="maybe"), "context"),
    ("resumes/ex_r1.json", lambda d: d["skills"][0].update(span=[0, 4]), "expected 'Kubernetes'"),
    ("resumes/ex_r1.json", lambda d: d["skills"][0].update(span=[0, 99999]), "outside text"),
    ("resumes/ex_r1.json", lambda d: d.update(text_sha256="0" * 64), "text_sha256"),
    ("resumes/ex_r1.json", lambda d: d.update(id="other"), "does not match"),
    ("resumes/ex_r1.json", lambda d: d["roles"][0].update(employment_type="gig"), "employment_type"),
    ("resumes/ex_r1.json", lambda d: d["education"][0].update(end="2021-13"), "end"),
    ("jobs/ex_j1.json", lambda d: d["skills"][0].update(importance="optional"), "importance"),
    ("pairs.json", lambda d: d[0].update(adjudicated=5), "adjudicated"),
])
def test_invalid_annotations_rejected(copy: Path, folder: str, change: Any, expected: str) -> None:
    edit(copy / folder, change)
    errors = errors_of(copy)
    assert any(expected in e for e in errors), errors


def test_split_overlap_rejected(copy: Path) -> None:
    edit(copy / "manifest.json", lambda d: d["splits"]["test"]["resumes"].append("ex_r1"))
    assert any("both dev and test" in e for e in errors_of(copy))


def test_cross_split_and_duplicate_pairs_rejected(copy: Path) -> None:
    def change(pairs: list[dict[str, Any]]) -> None:
        pairs.append({"resume_id": "ex_r1", "job_id": "ex_j2", "ratings": [], "adjudicated": None})
        pairs.append(dict(pairs[0]))
    edit(copy / "pairs.json", change)
    errors = errors_of(copy)
    assert any("crosses the dev/test boundary" in e for e in errors)
    assert any("duplicate pair" in e for e in errors)


def test_unknown_pair_ids_and_missing_files_rejected(copy: Path) -> None:
    edit(copy / "pairs.json", lambda d: d.append({"resume_id": "ghost", "job_id": "ex_j1",
                                                  "ratings": [], "adjudicated": None}))
    (copy / "jobs" / "ex_j2.json").unlink()
    errors = errors_of(copy)
    assert any("unknown resume or job" in e for e in errors)
    assert any("annotation file missing" in e for e in errors)


def test_frozen_test_split_detects_edits(copy: Path) -> None:
    (copy / "resumes" / "ex_r3.txt").write_text((copy / "resumes" / "ex_r3.txt").read_text() + "\nedited")
    assert any("checksum" in e or "text_sha256" in e for e in errors_of(copy))


def test_illustrative_status_requires_illustrative_provenance(copy: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ds, "is_git_ignored", lambda _: True)
    edit(copy / "manifest.json", lambda d: d.update(provenance="synthetic"))
    assert any("conflicts with dataset provenance" in e for e in errors_of(copy))


def test_personal_data_requires_consent(copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ds, "is_git_ignored", lambda _: True)
    edit(copy / "manifest.json", lambda d: d.update(contains_personal_data=True))
    assert any("consented_anonymised" in e for e in errors_of(copy))


def test_real_datasets_must_be_git_ignored(copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ds, "is_git_ignored", lambda _: False)
    edit(copy / "manifest.json", lambda d: d.update(provenance="synthetic"))
    assert any("git-ignored" in e for e in errors_of(copy))


def test_eval_data_and_reports_are_git_ignored() -> None:
    if subprocess.run(["git", "rev-parse"], cwd=ROOT, capture_output=True).returncode != 0:
        pytest.skip("not a git checkout")
    assert ds.is_git_ignored(ROOT / "eval" / "data" / "any" / "resume.pdf") is True
    assert ds.is_git_ignored(ROOT / "eval" / "reports" / "dev.json") is True
    assert ds.is_git_ignored(EXAMPLE / "manifest.json") is False


# --------------------------------------------------------------------------- #
# Dev/test separation
# --------------------------------------------------------------------------- #
def test_test_split_requires_explicit_opt_in() -> None:
    dataset, _ = ds.load_dataset(EXAMPLE)
    assert dataset is not None
    with pytest.raises(EvaluationRefused, match="held out"):
        evaluate(dataset, "test")
    assert evaluate(dataset, "test", allow_test=True)["meta"]["counts"]["resumes"] == 1


def test_unfrozen_test_split_refused(copy: Path) -> None:
    edit(copy / "manifest.json", lambda d: d["splits"]["test"].update(frozen=False))
    dataset, report = ds.load_dataset(copy)
    assert report.ok and dataset is not None
    with pytest.raises(EvaluationRefused, match="Freeze"):
        evaluate(dataset, "test", allow_test=True)


def test_dev_metrics_only_use_dev_documents() -> None:
    dataset, _ = ds.load_dataset(EXAMPLE)
    assert dataset is not None
    scores = evaluate(dataset, "dev")["relevance"]["scores"]
    assert {s["resume_id"] for s in scores} <= {"ex_r1", "ex_r2"}


# --------------------------------------------------------------------------- #
# Evidence levels
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(("status", "level"), [("single", "preliminary"), ("double", "preliminary"),
                                               ("draft", "preliminary"), ("adjudicated", "adjudicated")])
def test_evidence_level(copy: Path, monkeypatch: pytest.MonkeyPatch, status: str, level: str) -> None:
    monkeypatch.setattr(ds, "is_git_ignored", lambda _: True)
    edit(copy / "manifest.json", lambda d: d.update(provenance="synthetic"))
    # Statuses claiming independent double annotation must list two annotators (Phase 5.2B, H4).
    annotators = ["ann-a", "ann-b"] if status in ("double", "adjudicated") else ["ann-a"]
    for path in [*(copy / "resumes").glob("*.json"), *(copy / "jobs").glob("*.json")]:
        edit(path, lambda d: d["annotation"].update(status=status, annotators=annotators))
    dataset, report = ds.load_dataset(copy)
    assert dataset is not None
    assert evidence_level(dataset, "dev")[0] == level


@pytest.mark.parametrize("status", ["double", "adjudicated"])
def test_double_claim_with_one_annotator_is_rejected(copy: Path, monkeypatch: pytest.MonkeyPatch,
                                                     status: str) -> None:
    """A record may not claim independent double annotation with a single annotator (H4)."""
    monkeypatch.setattr(ds, "is_git_ignored", lambda _: True)
    edit(copy / "manifest.json", lambda d: d.update(provenance="synthetic"))
    for path in [*(copy / "resumes").glob("*.json"), *(copy / "jobs").glob("*.json")]:
        edit(path, lambda d: d["annotation"].update(status=status, annotators=["ann-a"]))
    dataset, report = ds.load_dataset(copy)
    assert dataset is not None
    assert any(f"status '{status}' requires at least 2 independent annotators" in e for e in report.errors)
    assert evidence_level(dataset, "dev")[0] == "preliminary"


# --------------------------------------------------------------------------- #
# Metrics (hand-computed expectations)
# --------------------------------------------------------------------------- #
def test_prf_counts() -> None:
    prf = m.set_prf({"a", "b", "c"}, {"b", "c", "d", "e"})
    assert (prf.tp, prf.fp, prf.fn) == (2, 1, 2)
    assert prf.precision == pytest.approx(2 / 3) and prf.recall == pytest.approx(0.5)
    assert prf.f1 == pytest.approx(2 * (2 / 3) * 0.5 / (2 / 3 + 0.5))
    assert m.PRF(0, 0, 0).f1 is None
    assert m.micro_prf([m.PRF(1, 0, 1), m.PRF(1, 1, 0)]).f1 == pytest.approx(2 / 3)
    assert m.macro_f1([m.PRF(1, 0, 1), m.PRF(0, 0, 0)]) == pytest.approx(2 / 3)


def test_ranking_metrics() -> None:
    assert m.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert m.spearman([1, 2], [1, 2]) is None and m.spearman([1, 1, 1], [1, 2, 3]) is None
    assert m.ndcg_at_k([3, 2, 1], [2, 1, 0], k=3) == pytest.approx(1.0)
    assert m.ndcg_at_k([1, 2, 3], [2, 1, 0], k=3) < 1.0
    assert m.pairwise_accuracy([3, 2, 1], [2, 1, 0]) == (1.0, 3)
    assert m.pairwise_accuracy([1, 2], [1, 1]) == (None, 0)


def test_error_and_agreement_metrics() -> None:
    assert m.mean_absolute_error([(10, 12), (5, 1)]) == pytest.approx(3.0)
    assert m.within([(10, 12), (5, 1)], 2) == pytest.approx(0.5)
    assert m.accuracy([("a", "a"), ("b", "c")]) == 0.5 and m.accuracy([]) is None
    kappa, n = m.mean_pairwise_kappa({"x": {"1": 0, "2": 2, "3": 4}, "y": {"1": 0, "2": 2, "3": 4}})
    assert kappa == pytest.approx(1.0) and n == 1
    assert m.bootstrap_ci([1.0, 2.0], lambda s: 1.0) is None
    interval = m.bootstrap_ci([1.0, 2.0, 3.0, 4.0], lambda s: sum(s) / len(s))  # type: ignore[arg-type]
    assert interval is not None and 1.0 <= interval[0] <= interval[1] <= 4.0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def test_cli_validate_run_and_freeze(copy: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["validate", str(copy)]) == 0
    out = tmp_path / "reports"
    assert cli.main(["run", str(copy), "--split", "dev", "--out", str(out)]) == 0
    assert len(list(out.glob("dev_*.json"))) == 1 and len(list(out.glob("dev_*.md"))) == 1
    assert cli.main(["run", str(copy), "--split", "test", "--out", str(out)]) == 2  # refused
    (copy / "jobs" / "ex_j2.txt").write_text("Frontend Engineer (fictional)\nReact required.\n")
    assert cli.main(["validate", str(copy)]) == 1  # frozen test split edited
    assert "ERROR" in capsys.readouterr().out


def test_cli_text_helper_prints_hash_and_spans(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["text", str(EXAMPLE), "resumes/ex_r1.txt", "--find", "Python"]) == 0
    output = capsys.readouterr().out
    annotation = json.loads((EXAMPLE / "resumes" / "ex_r1.json").read_text())
    assert annotation["text_sha256"] in output
    python_span = next(s["span"] for s in annotation["skills"] if s["skill"] == "Python")
    assert f"span {python_span}" in output


# --------------------------------------------------------------------------- #
# Deterministic reference dates
# --------------------------------------------------------------------------- #
class _FrozenClock:
    """Context helper that makes ``date.today()`` in the extractors return ``day``."""

    @staticmethod
    def install(monkeypatch: pytest.MonkeyPatch, day: str) -> None:
        import datetime as real_datetime

        import src.nlp.profile_extractor as profile

        fixed = real_datetime.date.fromisoformat(day)

        class FakeDate(real_datetime.date):
            @classmethod
            def today(cls) -> real_datetime.date:  # type: ignore[override]
                return fixed

        monkeypatch.setattr(profile, "date", FakeDate)


def _stable(result: dict[str, Any]) -> dict[str, Any]:
    """Drop the run timestamp and the random run id: the only fields that legitimately vary per run."""
    meta = {k: v for k, v in result["meta"].items() if k != "generated_at"}
    if "held_out_run" in meta:
        meta["held_out_run"] = {k: v for k, v in meta["held_out_run"].items() if k != "run_id"}
    return {**result, "meta": meta}


@pytest.mark.parametrize("split", ["dev", "test"])
def test_evaluation_independent_of_system_date(monkeypatch: pytest.MonkeyPatch, split: str) -> None:
    """Same dataset + same code give identical results on any calendar date."""
    dataset, _ = ds.load_dataset(EXAMPLE)
    assert dataset is not None
    results = []
    for day in ("2022-06-01", "2026-11-07", "2031-01-15"):
        _FrozenClock.install(monkeypatch, day)
        results.append(_stable(evaluate(dataset, split, allow_test=True)))
    assert results[0] == results[1] == results[2]


def test_present_role_scored_as_of_annotation_date(monkeypatch: pytest.MonkeyPatch) -> None:
    """ex_r3 ('Mar 2021 - Present', annotated 2026-11-07) needs 3+ years: met as of that date."""
    dataset, _ = ds.load_dataset(EXAMPLE)
    assert dataset is not None
    _FrozenClock.install(monkeypatch, "2022-06-01")  # only ~1.3 years by the system clock
    (score,) = evaluate(dataset, "test", allow_test=True)["relevance"]["scores"]
    reference = analyzer_as_of(date(2026, 11, 7))
    live = reference.analyze_text((EXAMPLE / "resumes" / "ex_r3.txt").read_text(),
                                  (EXAMPLE / "jobs" / "ex_j2.txt").read_text())
    assert score["ats"] == live.ats.overall
    assert live.experience.score == 1.0


def test_live_analysis_still_uses_the_real_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production behaviour is unchanged: a plain ResumeAnalyzer follows today's date."""
    from src.pipeline import ResumeAnalyzer

    resume = "EXPERIENCE\nDeveloper | Mar 2021 - Present"
    _FrozenClock.install(monkeypatch, "2022-06-01")
    early = ResumeAnalyzer().analyze_text(resume, "Python developer").experience.timeline_months
    _FrozenClock.install(monkeypatch, "2026-11-07")
    late = ResumeAnalyzer().analyze_text(resume, "Python developer").experience.timeline_months
    assert (early, late) == (16, 69)


def test_metamorphic_checks_independent_of_system_date(monkeypatch: pytest.MonkeyPatch) -> None:
    """Recorded metamorphic measurements are reproducible on any date."""
    from scripts.evaluation import metamorphic as mm

    outcomes = []
    for day in ("2022-06-01", "2031-01-15"):
        _FrozenClock.install(monkeypatch, day)
        mm.analyzer.cache_clear()
        outcomes.append(mm.check_role_in_projects())
    mm.analyzer.cache_clear()
    assert outcomes[0].baseline == outcomes[1].baseline
    assert outcomes[0].transformed == outcomes[1].transformed
