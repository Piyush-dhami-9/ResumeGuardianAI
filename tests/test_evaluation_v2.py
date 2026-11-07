"""Tests for the Phase 5.2B evaluation-framework readiness fixes.

Every dataset used here is a temporary copy of a committed FICTIONAL example;
nothing in the repository is modified and no real data is involved.
"""

from __future__ import annotations

import itertools
import json
import random
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import evaluate as cli  # noqa: E402
from scripts.evaluation import audit, privacy, snapshots  # noqa: E402
from scripts.evaluation import dataset as ds  # noqa: E402
from scripts.evaluation import duplicates as dup  # noqa: E402
from scripts.evaluation import metrics as m  # noqa: E402
from scripts.evaluation.harness import EvaluationRefused, evaluate, evidence_level  # noqa: E402
from scripts.evaluation.records import aggregate_job_importance, file_sha256, used_skills  # noqa: E402
from scripts.evaluation.report import render_markdown  # noqa: E402
from scripts.evaluation.workflow import (  # noqa: E402
    WorkflowError,
    adjudication_template,
    export_task,
    import_task,
)

V1 = ROOT / "eval" / "examples" / "illustrative"
V2 = ROOT / "eval" / "examples" / "illustrative-v2"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def read(path: Path) -> Any:
    return json.loads(path.read_text())


def write(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n")


def edit(path: Path, change: Any) -> None:
    data = read(path)
    change(data)
    write(path, data)


def errors_of(root: Path) -> list[str]:
    return ds.load_dataset(root)[1].errors


def warnings_of(root: Path) -> list[str]:
    return ds.load_dataset(root)[1].warnings


def refresh_snapshots(root: Path) -> None:
    """Re-create existing text snapshots after a test edited the documents."""
    for path in root.glob(f"{snapshots.SNAPSHOT_DIR}/*/*.json"):
        snapshot = read(path)
        folder, item_id, document = snapshot["folder"], snapshot["id"], snapshot["document"]
        snapshots.write_snapshot(path, snapshots.make_snapshot(
            root, folder, item_id, document, ds.extract_text(root, folder, document), snapshot["created_on"]))


def rehash_records(root: Path) -> None:
    """Recompute snapshots and text hashes, then adjudication source hashes (individual files changed)."""
    refresh_snapshots(root)
    for path in root.glob("annotations/*/*/*.json"):
        folder, item_id = path.parts[-2], path.stem
        edit(path, lambda d: d.update(text_sha256=ds.text_sha256(ds.extract_text(root, folder, d["document"]))))
    for path in root.glob("adjudicated/*/*.json"):
        folder, item_id = path.parts[-2], path.stem

        def update(d: dict[str, Any]) -> None:
            d["text_sha256"] = ds.text_sha256(ds.extract_text(root, folder, d["document"]))
            for source in d["record"]["sources"]:
                source["sha256"] = file_sha256(root / "annotations" / source["annotator"] / folder / f"{item_id}.json")
        edit(path, update)


def make_synthetic(target: Path) -> Path:
    """A writable, NON-illustrative copy of the v2 example, as a synthetic dataset would look.

    Each document gets a marker line so it is not byte-identical to the committed example
    (which validation would reject as contaminated test data).
    """
    shutil.copytree(V2, target)
    (target / audit.AUDIT_FILE).unlink()
    edit(target / "manifest.json", lambda d: (d.update(provenance="synthetic", name="synthetic-copy"),
                                              d["splits"]["test"].update(frozen=False, sha256=None)))
    for meta in target.glob("*/*.meta.json"):
        edit(meta, lambda d: d.update(provenance="synthetic", author_role="non_developer"))
        document = meta.parent / read(meta)["document"]
        document.write_text(document.read_text() + "Synthetic copy for automated tests.\n")
    for path in target.glob("annotations/*/*/*.json"):
        edit(path, lambda d: d["record"].update(status="submitted"))
    for path in target.glob("adjudicated/*/*.json"):
        edit(path, lambda d: d["record"].update(status="adjudicated"))
    for path in target.glob("ratings/*.json"):
        edit(path, lambda d: d.update(status="submitted"))
    edit(target / "adjudicated" / "pairs.json", lambda d: [o.update(status="adjudicated") for o in d])
    rehash_records(target)
    return target


@pytest.fixture()
def v1(tmp_path: Path) -> Path:
    target = tmp_path / "v1"
    shutil.copytree(V1, target)
    return target


@pytest.fixture()
def v2(tmp_path: Path) -> Path:
    target = tmp_path / "v2"
    shutil.copytree(V2, target)
    return target


@pytest.fixture()
def syn(tmp_path: Path) -> Path:
    return make_synthetic(tmp_path / "syn")


def test_synthetic_fixture_is_valid_and_fully_adjudicated(syn: Path) -> None:
    dataset, report = ds.load_dataset(syn)
    assert report.ok, report.errors
    assert dataset is not None
    assert evidence_level(dataset, "dev")[0] == "adjudicated"
    assert evidence_level(dataset, "test")[0] == "adjudicated"


# --------------------------------------------------------------------------- #
# H1: job skill importance aggregation
# --------------------------------------------------------------------------- #
def mention(importance: str, skill: str = "Python") -> dict[str, str]:
    return {"skill": skill, "importance": importance}


@pytest.mark.parametrize(("sequence", "expected"), [
    (["required", "preferred"], "required"),
    (["preferred", "required"], "required"),
    (["required", "negated"], "required"),
    (["negated", "required"], "required"),
    (["preferred", "negated"], "preferred"),
    (["negated", "preferred"], "preferred"),
    (["negated", "negated"], "negated"),
    (["preferred", "preferred"], "preferred"),
    (["required", "preferred", "negated", "preferred"], "required"),
])
def test_importance_aggregation(sequence: list[str], expected: str) -> None:
    assert aggregate_job_importance([mention(i) for i in sequence]) == {"Python": expected}


def test_importance_aggregation_is_order_independent() -> None:
    mentions = [mention("negated"), mention("preferred"), mention("required"),
                mention("preferred", "Java"), mention("negated", "Java"), mention("negated", "Go")]
    results = {json.dumps(aggregate_job_importance(list(p)), sort_keys=True)
               for p in itertools.permutations(mentions)}
    assert results == {json.dumps({"Python": "required", "Java": "preferred", "Go": "negated"}, sort_keys=True)}


def test_resume_used_skills_are_order_independent() -> None:
    mentions = [{"skill": "Docker", "context": "aspirational"}, {"skill": "Docker", "context": "used"},
                {"skill": "Java", "context": "negated"}]
    assert all(used_skills(p) == {"Docker"} for p in itertools.permutations(mentions))


def _job_metrics(root: Path) -> dict[str, Any]:
    dataset, report = ds.load_dataset(root)
    assert report.ok, report.errors
    assert dataset is not None
    result = evaluate(dataset, "dev")
    return {"job": result["job_skills"], "errors": result["errors"]["job_skills"]}


def test_later_mentions_do_not_overwrite_required_in_harness(v1: Path) -> None:
    """Regression (audit H1): a later preferred/negated mention once made Python a false positive."""
    baseline = _job_metrics(v1)
    path = v1 / "jobs" / "ex_j1.json"
    python = next(s for s in read(path)["skills"] if s["skill"] == "Python")
    edit(path, lambda d: d["skills"].extend([dict(python, importance="preferred"), dict(python, importance="negated")]))
    after = _job_metrics(v1)
    assert after["job"]["negated_skills_extracted"] == baseline["job"]["negated_skills_extracted"]
    assert after["job"]["precision"] == baseline["job"]["precision"]
    assert after["job"]["importance_accuracy"] == baseline["job"]["importance_accuracy"]
    assert all("Python" not in e["false_positives"] for e in after["errors"])


def test_harness_job_metrics_do_not_depend_on_mention_order(v1: Path) -> None:
    path = v1 / "jobs" / "ex_j1.json"
    python = next(s for s in read(path)["skills"] if s["skill"] == "Python")
    edit(path, lambda d: d["skills"].extend([dict(python, importance="negated")]))
    forward = _job_metrics(v1)
    edit(path, lambda d: d["skills"].reverse())
    assert _job_metrics(v1) == forward


def test_repeated_resume_mentions_with_different_contexts(v1: Path) -> None:
    """A used skill that is also mentioned aspirationally stays used, whatever the order."""
    path = v1 / "resumes" / "ex_r1.json"
    python = next(s for s in read(path)["skills"] if s["skill"] == "Python")
    dataset, _ = ds.load_dataset(v1)
    assert dataset is not None
    before = evaluate(dataset, "dev")["resume_skills"]
    edit(path, lambda d: d["skills"].insert(0, dict(python, context="aspirational")))
    dataset, _ = ds.load_dataset(v1)
    assert dataset is not None
    after = evaluate(dataset, "dev")["resume_skills"]
    assert (after["tp"], after["fp"], after["fn"]) == (before["tp"], before["fp"], before["fn"])


# --------------------------------------------------------------------------- #
# H2: cross-split duplicate detection
# --------------------------------------------------------------------------- #
def _add_dev_resume(root: Path, item_id: str, text: str) -> None:
    (root / "resumes" / f"{item_id}.txt").write_text(text)
    annotation = read(root / "resumes" / "ex_r1.json")
    annotation.update(id=item_id, document=f"{item_id}.txt", skills=[], education=[], roles=[],
                      experience_months=None,
                      text_sha256=ds.text_sha256(ds.extract_text(root, "resumes", f"{item_id}.txt")))
    write(root / "resumes" / f"{item_id}.json", annotation)
    edit(root / "manifest.json", lambda d: d["splits"]["dev"]["resumes"].append(item_id))


def test_identical_document_under_new_id_across_splits_rejected(v1: Path) -> None:
    """Regression (audit H2): the test resume copied into dev as ex_r9 used to validate silently."""
    _add_dev_resume(v1, "ex_r9", (v1 / "resumes" / "ex_r3.txt").read_text())
    errors = errors_of(v1)
    assert any("dev 'ex_r9' and test 'ex_r3'" in e and "identical extracted text" in e for e in errors), errors


def test_whitespace_case_and_bullet_variant_rejected(v1: Path) -> None:
    original = (v1 / "resumes" / "ex_r3.txt").read_text()
    variant = original.upper().replace("\n", "\r\n\r\n").replace("- ", "•   ") + "   \n"
    assert variant != original
    _add_dev_resume(v1, "ex_r9", variant)
    errors = errors_of(v1)
    assert any("dev 'ex_r9' and test 'ex_r3'" in e and "normalising" in e for e in errors), errors


def test_distinct_documents_are_not_flagged(v1: Path) -> None:
    _add_dev_resume(v1, "ex_r9", "Morgan Diaz (fictional)\n\nEXPERIENCE\nQA Engineer | Jan 2020 - Dec 2022\n"
                                 "- Wrote Selenium and Cypress tests.\n")
    dataset, report = ds.load_dataset(v1)
    assert report.ok, report.errors
    assert not [w for w in report.warnings if "ex_r9" in w and "duplicate" in w]


def test_near_duplicates_are_warned_not_rejected() -> None:
    base = " ".join(f"word{i}" for i in range(60))
    near = base.replace("word59", "changed")
    found = dup.find_duplicates("resumes", {("dev", "a"): base, ("test", "b"): near})
    assert [(d.level, d.crosses_splits) for d in found] == [("near", True)]
    assert dup.find_duplicates("resumes", {("dev", "a"): base, ("test", "b"): "something else entirely"}) == []


def test_duplicate_within_one_split_is_a_warning(v1: Path) -> None:
    _add_dev_resume(v1, "ex_r9", (v1 / "resumes" / "ex_r1.txt").read_text())
    dataset, report = ds.load_dataset(v1)
    assert not [e for e in report.errors if "ex_r9" in e], report.errors
    assert any("ex_r9" in w and "within one split" in w for w in report.warnings)


def test_existing_split_overlap_check_still_applies(v1: Path) -> None:
    edit(v1 / "manifest.json", lambda d: d["splits"]["test"]["resumes"].append("ex_r1"))
    assert any("both dev and test" in e for e in errors_of(v1))


def test_group_may_not_span_splits(syn: Path) -> None:
    edit(syn / "resumes" / "ex2_r3.meta.json", lambda d: d.update(group_id="g_ex2_r1"))
    assert any("group 'resumes:g_ex2_r1' has documents in both dev and test" in e for e in errors_of(syn))


def test_test_document_identical_to_committed_example_rejected(syn: Path) -> None:
    shutil.copyfile(V2 / "resumes" / "ex2_r3.txt", syn / "resumes" / "ex2_r3.txt")
    rehash_records(syn)
    assert any("identical to eval/examples/illustrative-v2/resumes/ex2_r3.txt" in e for e in errors_of(syn))


# --------------------------------------------------------------------------- #
# Independent annotation records (schema 2.0)
# --------------------------------------------------------------------------- #
def test_v2_illustrative_example_validates_and_is_frozen() -> None:
    dataset, report = ds.load_dataset(V2)
    assert report.ok, report.errors
    assert dataset is not None and dataset.schema_version == "2.0"
    assert dataset.manifest["splits"]["test"]["frozen"] is True
    assert set(dataset.individual[("resumes", "ex2_r1")]) == {"ann01", "ann02"}
    result = evaluate(dataset, "test", allow_test=True)
    assert result["meta"]["evidence_level"] == "illustrative"
    assert "NOT accuracy measurements" in render_markdown(result)


def test_originals_are_preserved_and_reference_is_the_adjudicated_record(syn: Path) -> None:
    dataset, _ = ds.load_dataset(syn)
    assert dataset is not None
    originals = dataset.individual[("resumes", "ex2_r1")]
    docker = {p: next(s["context"] for s in r["skills"] if s["skill"] == "Docker") for p, r in originals.items()}
    assert docker == {"ann01": "aspirational", "ann02": "used"}
    reference = dataset.resumes["ex2_r1"]
    assert reference["record"]["kind"] == "adjudicated"
    assert reference["annotation"]["status"] == "adjudicated"
    assert next(s["context"] for s in reference["skills"] if s["skill"] == "Docker") == "aspirational"


def test_individual_record_edited_after_adjudication_rejected(syn: Path) -> None:
    edit(syn / "annotations" / "ann02" / "resumes" / "ex2_r1.json", lambda d: d.update(experience_months=12))
    assert any("changed after adjudication" in e for e in errors_of(syn))


def test_double_annotation_without_adjudication_is_excluded(syn: Path) -> None:
    (syn / "adjudicated" / "resumes" / "ex2_r1.json").unlink()
    dataset, report = ds.load_dataset(syn)
    assert report.ok, report.errors
    assert dataset is not None
    assert dataset.statuses[("resumes", "ex2_r1")] == "double"
    assert dataset.excluded[("resumes", "ex2_r1")] == "awaiting adjudication"
    result = evaluate(dataset, "dev")
    assert result["meta"]["evidence_level"] == "preliminary"
    assert result["meta"]["counts"]["resumes_evaluated"] == 1
    assert "resumes/ex2_r1" in result["meta"]["excluded"]


def test_one_annotator_cannot_be_double_or_adjudicated(syn: Path) -> None:
    """With one submitted record the status is 'single', and adjudication of one source is invalid."""
    shutil.rmtree(syn / "annotations" / "ann02" / "jobs")
    (syn / "adjudicated" / "jobs" / "ex2_j1.json").unlink()
    dataset, report = ds.load_dataset(syn)
    assert dataset is not None
    assert dataset.statuses[("jobs", "ex2_j1")] == "single"
    assert any("1 of 2 required independent annotations" in w for w in report.warnings)
    assert evidence_level(dataset, "dev")[0] == "preliminary"
    edit(syn / "adjudicated" / "resumes" / "ex2_r1.json", lambda d: d["record"]["sources"].pop())
    assert any("sources" in e for e in errors_of(syn))


def test_adjudication_source_without_record_rejected(syn: Path) -> None:
    edit(syn / "adjudicated" / "resumes" / "ex2_r1.json",
         lambda d: d["record"]["sources"][1].update(annotator="ann03"))
    errors = errors_of(syn)
    assert any("source 'ann03' has no submitted individual record" in e for e in errors)


@pytest.mark.parametrize(("change", "expected"), [
    (lambda d: d["people"].append({"id": "ann01", "roles": ["pair_rater"]}), "listed twice"),
    (lambda d: d["people"].append({"id": "Jane Doe", "roles": ["pair_rater"]}), "does not match"),
    (lambda d: d["people"].append({"id": "someone@university.edu", "roles": ["pair_rater"]}), "does not match"),
    (lambda d: d["people"][0].update(roles=["pair_rater"]), "does not have the role 'resume_annotator'"),
    (lambda d: d.update(guidelines_version="3.0"), "not accepted by this dataset"),
])
def test_annotator_identity_roles_and_guideline_version(syn: Path, change: Any, expected: str) -> None:
    edit(syn / "manifest.json", change)
    errors = errors_of(syn)
    assert any(expected in e for e in errors), errors


def test_record_annotator_must_match_folder(syn: Path) -> None:
    edit(syn / "annotations" / "ann01" / "jobs" / "ex2_j1.json", lambda d: d["record"].update(annotator="ann02"))
    assert any("does not match folder 'ann01'" in e for e in errors_of(syn))


def test_accepted_guideline_versions(syn: Path) -> None:
    edit(syn / "manifest.json", lambda d: d.update(guidelines_version="2.1", accepted_guidelines_versions=["2.0"]))
    assert errors_of(syn) == []


def test_draft_records_are_not_references(syn: Path) -> None:
    for person in ("ann01", "ann02"):
        edit(syn / "annotations" / person / "resumes" / "ex2_r2.json", lambda d: d["record"].update(status="draft"))
    (syn / "adjudicated" / "resumes" / "ex2_r2.json").unlink()
    dataset, report = ds.load_dataset(syn)
    assert dataset is not None
    assert dataset.excluded[("resumes", "ex2_r2")] == "no submitted annotation"


def test_v2_records_must_not_sit_next_to_documents(syn: Path) -> None:
    shutil.copyfile(syn / "adjudicated" / "resumes" / "ex2_r1.json", syn / "resumes" / "ex2_r1.json")
    assert any("not next to the document" in e for e in errors_of(syn))


# --------------------------------------------------------------------------- #
# Pair ratings and adjudication
# --------------------------------------------------------------------------- #
def ratings_path(root: Path, rater: str) -> Path:
    return root / "ratings" / f"{rater}.json"


@pytest.mark.parametrize(("change", "expected"), [
    (lambda d: d["ratings"][0].update(overall=5), "overall"),
    (lambda d: d["ratings"][0].update(skill_alignment=3), "skill_alignment"),
    (lambda d: d["ratings"][0].update(confidence="certain"), "confidence"),
    (lambda d: d["ratings"][0].update(rationale=""), "rationale"),
    (lambda d: d.update(blind_confirmed=False), "blind_confirmed"),
    (lambda d: d["ratings"].append(dict(d["ratings"][0])), "rated twice"),
    (lambda d: d["ratings"].append(dict(d["ratings"][0], resume_id="ex2_r2", job_id="ex2_j2")), "not in the pair design"),
    (lambda d: d["ratings"][0]["evidence"][0].update(quote="SQL"), "expected 'SQL'"),
])
def test_rating_validation(syn: Path, change: Any, expected: str) -> None:
    edit(ratings_path(syn, "rat01"), change)
    errors = errors_of(syn)
    assert any(expected in e for e in errors), errors


def outcomes_path(root: Path) -> Path:
    return root / "adjudicated" / "pairs.json"


def test_rating_changed_after_adjudication_rejected(syn: Path) -> None:
    edit(ratings_path(syn, "rat02"), lambda d: d["ratings"][1].update(overall=2))
    assert any("changed after adjudication" in e for e in errors_of(syn))


@pytest.mark.parametrize(("index", "change", "expected"), [
    (1, {"method": "unanimous"}, "require method 'adjudicator_choice'"),
    (1, {"overall": 3}, "must be resolved to one of [0, 1]"),
    (0, {"overall": 2}, "cannot be adjudicated to 2"),
    (0, {"method": "discussion"}, "require method 'unanimous'"),
])
def test_pair_adjudication_rules(syn: Path, index: int, change: dict[str, Any], expected: str) -> None:
    edit(outcomes_path(syn), lambda d: d[index].update(change))
    errors = errors_of(syn)
    assert any(expected in e for e in errors), errors


def test_two_point_disagreement_requires_discussion(syn: Path) -> None:
    edit(ratings_path(syn, "rat02"), lambda d: d["ratings"][1].update(overall=2))   # 0 vs 2

    def update(outcomes: list[dict[str, Any]]) -> None:
        from scripts.evaluation.records import rating_sha256
        rating = read(ratings_path(syn, "rat02"))["ratings"][1]
        outcomes[1]["sources"][1]["sha256"] = rating_sha256("rat02", rating)
    edit(outcomes_path(syn), update)
    assert any("require method 'discussion'" in e for e in errors_of(syn))
    edit(outcomes_path(syn), lambda d: d[1].update(method="discussion", overall=1))
    assert errors_of(syn) == []


def test_pair_adjudication_needs_two_sources(syn: Path) -> None:
    edit(outcomes_path(syn), lambda d: d[0]["sources"].pop())
    assert any("sources" in e for e in errors_of(syn))


def test_missing_ratings_are_reported_and_keep_evidence_preliminary(syn: Path) -> None:
    """Regression (audit H3): evidence level used to ignore pair ratings."""
    edit(ratings_path(syn, "rat02"), lambda d: d["ratings"].pop(0))
    edit(outcomes_path(syn), lambda d: d.pop(0))
    dataset, report = ds.load_dataset(syn)
    assert dataset is not None and report.ok, report.errors
    assert any("('ex2_r1', 'ex2_j1') has 1 of 2 required ratings" in w for w in report.warnings)
    level, banner = evidence_level(dataset, "dev")
    assert level == "preliminary" and "1 rated pair(s)" in banner
    counts = evaluate(dataset, "dev")["meta"]["counts"]
    assert counts["pairs_by_status"] == {"adjudicated": 1, "rated": 1}


def test_v1_evidence_level_includes_pairs(v1: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression (audit H3, schema 1.0): documents adjudicated but a pair is not."""
    monkeypatch.setattr(ds, "is_git_ignored", lambda _: True)
    edit(v1 / "manifest.json", lambda d: d.update(provenance="synthetic"))
    for path in [*(v1 / "resumes").glob("*.json"), *(v1 / "jobs").glob("*.json")]:
        edit(path, lambda d: d["annotation"].update(status="adjudicated", annotators=["a1", "a2"]))
    dataset, _ = ds.load_dataset(v1)
    assert dataset is not None
    assert evidence_level(dataset, "dev")[0] == "adjudicated"
    edit(v1 / "pairs.json", lambda d: d[0].update(adjudicated=None))
    dataset, _ = ds.load_dataset(v1)
    assert dataset is not None
    assert evidence_level(dataset, "dev")[0] == "preliminary"


def test_v1_adjudicated_pair_needs_two_ratings(v1: Path) -> None:
    edit(v1 / "pairs.json", lambda d: d[0]["ratings"].pop())
    assert any("adjudication needs at least 2" in e for e in errors_of(v1))


# --------------------------------------------------------------------------- #
# Metric corrections
# --------------------------------------------------------------------------- #
def _add_out_of_database_skill(root: Path) -> None:
    """Append 'Salesforce' (not in the skill database) as a used skill of dev resume ex_r1."""
    path = root / "resumes" / "ex_r1.txt"
    path.write_text(path.read_text() + "- Administered Salesforce for sales teams.\n")
    text = ds.extract_text(root, "resumes", "ex_r1.txt")
    start = text.index("Salesforce")

    def update(d: dict[str, Any]) -> None:
        d["text_sha256"] = ds.text_sha256(text)
        d["skills"].append({"skill": "Salesforce", "surface": "Salesforce", "span": [start, start + 10],
                            "section": "experience", "context": "used"})
    edit(root / "resumes" / "ex_r1.json", update)


def test_out_of_database_skill_is_coverage_not_a_false_negative(v1: Path) -> None:
    """Regression (audit H7)."""
    dataset, _ = ds.load_dataset(v1)
    assert dataset is not None
    before = evaluate(dataset, "dev")["resume_skills"]
    _add_out_of_database_skill(v1)
    dataset, report = ds.load_dataset(v1)
    assert report.ok, report.errors
    assert dataset is not None
    result = evaluate(dataset, "dev")
    skills = result["resume_skills"]
    assert (skills["tp"], skills["fp"], skills["fn"]) == (before["tp"], before["fp"], before["fn"])
    assert skills["recall"] == before["recall"]
    assert skills["gold_skills_not_in_database"] == {"Salesforce": 1}
    assert skills["database_coverage"] == pytest.approx(skills["gold_skills_in_database"] / skills["gold_skills_total"], abs=1e-4)
    assert skills["database_coverage"] < 1.0
    assert skills["recall_including_out_of_database"] < skills["recall"]
    assert all("Salesforce" not in e["false_negatives"] for e in result["errors"]["resume_skills"])


def test_alias_used_as_skill_name_is_flagged(v1: Path) -> None:
    edit(v1 / "resumes" / "ex_r1.json", lambda d: d["skills"][3].update(skill="Postgres"))
    assert any("'Postgres' is an alias or variant of database skill 'PostgreSQL'" in w for w in warnings_of(v1))


def test_new_education_and_experience_metrics(syn: Path) -> None:
    dataset, _ = ds.load_dataset(syn)
    assert dataset is not None
    dev = evaluate(dataset, "dev")
    edu, exp = dev["education"], dev["experience"]
    assert edu["resume_field"]["gold_fields_total"] == 2          # Statistics, Computer Science
    assert edu["resume_field"]["vocabulary_coverage"] == 1.0
    assert edu["job_field"]["gold_fields_total"] == 1             # Statistics
    assert edu["related_field_n"] == 1
    assert edu["job_preferred_levels_accuracy"] is not None
    assert exp["stated_years_n"] == 2                             # ex2_r1 states 3, ex2_r2 states none
    assert exp["stated_years_accuracy"] is not None


def test_stated_years_compares_none_to_none(v1: Path) -> None:
    dataset, _ = ds.load_dataset(v1)
    assert dataset is not None
    experience = evaluate(dataset, "dev")["experience"]
    assert experience["stated_years_n"] == 2 and experience["stated_years_accuracy"] == 1.0


def test_category_reporting_suppresses_small_samples(syn: Path) -> None:
    dataset, _ = ds.load_dataset(syn)
    assert dataset is not None
    categories = evaluate(dataset, "dev")["resume_skills"]["by_category"]
    assert categories and all(not c["sufficient_sample"] and c["f1"] is None for c in categories.values())
    assert all(c["support"] < 10 for c in categories.values())


# --------------------------------------------------------------------------- #
# Statistical reporting
# --------------------------------------------------------------------------- #
def _clustered_rows(n_resumes: int = 8, n_jobs: int = 5, seed: int = 1) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    resume_effect = {f"r{i}": rng.gauss(0, 1) for i in range(n_resumes)}
    rows = []
    for r, effect in resume_effect.items():
        for j in range(n_jobs):
            rating = effect + rng.gauss(0, 0.3)
            rows.append({"r": r, "j": f"j{j}", "x": rating + rng.gauss(0, 1.0), "y": rating})
    return rows


def _rho(rows: list[dict[str, Any]]) -> float | None:
    return m.spearman([r["x"] for r in rows], [r["y"] for r in rows])


def test_crossed_bootstrap_is_wider_than_naive_for_clustered_data() -> None:
    rows = _clustered_rows()
    crossed = m.crossed_bootstrap_ci(rows, lambda r: r["r"], lambda r: r["j"], _rho)
    naive = m.bootstrap_ci(rows, _rho)  # type: ignore[arg-type]
    assert crossed.interval is not None and naive is not None
    assert crossed.interval[1] - crossed.interval[0] > naive[1] - naive[0]
    assert -1.0 <= crossed.interval[0] <= crossed.interval[1] <= 1.0
    again = m.crossed_bootstrap_ci(rows, lambda r: r["r"], lambda r: r["j"], _rho)
    assert again == crossed  # seeded and deterministic
    assert "pigeonhole" in crossed.method


def test_crossed_bootstrap_refuses_too_few_documents() -> None:
    rows = _clustered_rows(n_resumes=4, n_jobs=5)
    estimate = m.crossed_bootstrap_ci(rows, lambda r: r["r"], lambda r: r["j"], _rho)
    assert estimate.interval is None and "4 resumes" in estimate.note


def test_small_example_reports_no_interval_with_reason() -> None:
    dataset, _ = ds.load_dataset(V2)
    assert dataset is not None
    relevance = evaluate(dataset, "dev")["relevance"]
    assert relevance["spearman_ats_ci95"] is None
    assert relevance["spearman_ci_note"].startswith("not computed")
    assert "Interval:" in render_markdown(evaluate(dataset, "dev"))


# --------------------------------------------------------------------------- #
# Frozen test protection, audit trail and run logs
# --------------------------------------------------------------------------- #
def freeze(root: Path) -> int:
    return cli.main(["freeze-test", str(root)])


def test_freeze_is_immutable(v2: Path) -> None:
    manifest = (v2 / "manifest.json").read_bytes()
    assert freeze(v2) == 2
    assert (v2 / "manifest.json").read_bytes() == manifest
    v1_manifest = (V1 / "manifest.json").read_bytes()
    assert cli.main(["freeze-test", str(V1)]) == 2  # committed example: refused, untouched
    assert (V1 / "manifest.json").read_bytes() == v1_manifest


def test_freeze_requires_full_adjudication(syn: Path) -> None:
    edit(outcomes_path(syn), lambda d: d.pop(2))  # the test pair
    assert freeze(syn) == 2
    assert read(syn / "manifest.json")["splits"]["test"]["frozen"] is False


def test_freeze_records_audit_and_detects_manual_changes(syn: Path) -> None:
    assert freeze(syn) == 0
    entries = audit.read(syn / audit.AUDIT_FILE)
    assert entries[-1]["action"] == audit.FREEZE
    assert entries[-1]["sha256"] == read(syn / "manifest.json")["splits"]["test"]["sha256"]
    assert errors_of(syn) == []
    edit(syn / "manifest.json", lambda d: d["splits"]["test"].update(frozen=False, sha256=None))
    assert any("unfrozen without a recorded reset" in e for e in errors_of(syn))


def test_hand_refreeze_is_detected(syn: Path) -> None:
    assert freeze(syn) == 0
    edit(syn / "annotations" / "ann01" / "resumes" / "ex2_r3.json", lambda d: d.update(experience_months=1))
    edit(syn / "manifest.json", lambda d: d["splits"]["test"].update(sha256=ds.test_split_checksum(ds.load_dataset(syn)[0])))  # type: ignore[arg-type]
    errors = errors_of(syn)
    assert any("differs from the last freeze recorded" in e or "changed after adjudication" in e for e in errors)


def test_v2_test_checksum_covers_ratings_and_outcomes(syn: Path) -> None:
    assert freeze(syn) == 0
    edit(outcomes_path(syn), lambda d: d[2].update(rationale="edited after freezing"))
    assert any("checksum mismatch" in e for e in errors_of(syn))


def test_audit_tampering_is_detected(syn: Path) -> None:
    assert freeze(syn) == 0
    path = syn / audit.AUDIT_FILE
    entry = json.loads(path.read_text().splitlines()[0])
    entry["sha256"] = "0" * 64
    path.write_text(json.dumps(entry) + "\n")
    assert any("modified after it was written" in e for e in errors_of(syn))


def test_reset_procedure(syn: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert freeze(syn) == 0
    checksum = read(syn / "manifest.json")["splits"]["test"]["sha256"]
    reason = "documented annotation error in ex2_r3 dates"
    base = ["reset-test-freeze", str(syn), "--by", "adj01"]
    assert cli.main(base + ["--reason", reason, "--confirm-checksum", "0" * 64]) == 2
    assert cli.main(base + ["--reason", "oops", "--confirm-checksum", checksum]) == 2
    assert read(syn / "manifest.json")["splits"]["test"]["frozen"] is True
    assert cli.main(base + ["--reason", reason, "--confirm-checksum", checksum]) == 0
    assert read(syn / "manifest.json")["splits"]["test"]["frozen"] is False
    last = audit.read(syn / audit.AUDIT_FILE)[-1]
    assert (last["action"], last["previous_sha256"], last["reason"], last["by"]) == (audit.RESET, checksum, reason, "adj01")
    dataset, report = ds.load_dataset(syn)
    assert report.ok and dataset is not None
    with pytest.raises(EvaluationRefused, match="Freeze"):
        evaluate(dataset, "test", allow_test=True)
    assert freeze(syn) == 0
    dataset, _ = ds.load_dataset(syn)
    assert dataset is not None
    with pytest.raises(EvaluationRefused, match="purpose"):  # allow_test alone authorizes nothing
        evaluate(dataset, "test", allow_test=True)
    result = evaluate(dataset, "test", allow_test=True, purpose="after documented reset", authorized_by="own01")
    assert result["meta"]["test_freeze_resets"] == 1
    assert any("reset 1 time" in note for note in result["meta"]["limitations"])


def test_run_logs_and_reports_are_never_overwritten(syn: Path, tmp_path: Path) -> None:
    out = tmp_path / "reports"
    for _ in range(2):
        assert cli.main(["run", str(syn), "--split", "dev", "--out", str(out)]) == 0
    assert len(list(out.glob("dev_*.json"))) == 2 and len(list(out.glob("dev_*.md"))) == 2
    entries = audit.read(out / audit.RUN_LOG_FILE)
    assert audit.verify(out / audit.RUN_LOG_FILE) == []
    assert [e["split"] for e in entries] == ["dev", "dev"]
    for key in ("timestamp", "dataset", "dataset_checksum", "commit", "config", "kind", "reports"):
        assert key in entries[0], key
    assert entries[0]["kind"] == "development"
    assert entries[0]["config"]["skills_db_sha256"] and entries[0]["config"]["weights"]["similarity"] == 0.45
    report = read(out / entries[0]["reports"][0])
    assert report["meta"]["run"]["dataset_checksum"] == entries[0]["dataset_checksum"]


def test_exclusive_write_adds_suffix(tmp_path: Path) -> None:
    first = cli._exclusive_write(tmp_path / "r.json", "a")
    second = cli._exclusive_write(tmp_path / "r.json", "b")
    assert (first.name, second.name) == ("r.json", "r-2.json")
    assert first.read_text() == "a" and second.read_text() == "b"


def test_test_runs_need_purpose_and_are_numbered(syn: Path, tmp_path: Path) -> None:
    out = tmp_path / "reports"
    assert freeze(syn) == 0
    test_run = ["run", str(syn), "--split", "test", "--use-test-split", "--out", str(out)]
    assert cli.main(test_run) == 2
    assert cli.main(test_run + ["--purpose", "pre-registered baseline"]) == 2  # no authorizer
    test_run += ["--authorized-by", "own01"]
    assert cli.main(test_run + ["--purpose", "pre-registered baseline"]) == 0
    assert cli.main(test_run + ["--purpose", "second milestone"]) == 2  # budget of 1 per freeze used up
    assert cli.main(["authorize-test-run", str(syn), "--by", "own01",
                     "--reason", "second pre-registered milestone"]) == 0
    assert cli.main(test_run + ["--purpose", "second milestone"]) == 0
    entries = [e for e in audit.read(out / audit.RUN_LOG_FILE) if e["split"] == "test"]
    assert [(e["kind"], e["test_run_number"]) for e in entries] == [("held-out test", 1), ("held-out test", 2)]
    markdown = sorted(out.glob("test_*.md"))[-1].read_text()
    assert "HELD-OUT TEST RUN #" in markdown


def test_reports_for_real_data_refused_in_tracked_folders(syn: Path, tmp_path: Path,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "is_git_ignored", lambda _: False)
    assert cli.main(["run", str(syn), "--split", "dev", "--out", str(tmp_path / "tracked")]) == 2
    assert not (tmp_path / "tracked").exists()


# --------------------------------------------------------------------------- #
# Privacy and provenance
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(("text", "kinds"), [
    ("Contact: firstname.lastname@gmail.com", ["e-mail address"]),
    ("alex@example.com, sam@school.test", []),
    ("Phone: +91 98765 43210", ["telephone number"]),
    ("Phone: +1 555 0142", []),
    ("linkedin.com/in/someone", ["profile URL"]),
    ("Date of Birth: 01/02/1999", ["date of birth"]),
    ("SSN 123-45-6789", ["national ID-like number"]),
    ("Jan 2019 - Dec 2023 | 2017 - 2021, 2022 - 2023", []),
])
def test_personal_identifier_scan(text: str, kinds: list[str]) -> None:
    findings = privacy.scan_text(text)
    assert [f.kind for f in findings] == kinds
    assert all(len(f.excerpt) <= 4 or f.kind == "date of birth" for f in findings)  # values are masked


def test_identifier_in_document_or_notes_rejected(syn: Path) -> None:
    edit(syn / "annotations" / "ann01" / "resumes" / "ex2_r1.json",
         lambda d: d["record"].update(notes="ask firstname.lastname@gmail.com"))
    errors = errors_of(syn)
    assert any("/record/notes: possible personal identifier: e-mail address" in e for e in errors), errors
    document = syn / "jobs" / "ex2_j1.txt"
    document.write_text(document.read_text() + "Recruiter: +91 98765 43210\n")
    assert any("jobs/ex2_j1.txt: possible personal identifier: telephone number" in e for e in errors_of(syn))


@pytest.mark.parametrize(("change", "expected"), [
    (lambda d: d.update(provenance="consented_anonymised"), "need a consent_id"),
    (lambda d: d.update(anonymisation={"status": "pending"}), "anonymisation is pending"),
    (lambda d: d.update(provenance="public_licensed"), "need a licence"),
    (lambda d: d.update(contains_personal_data=True), "requires provenance 'consented_anonymised'"),
    (lambda d: d.update(retention={"delete_after": (date.today() - timedelta(days=1)).isoformat()}),
     "retention period ended"),
    (lambda d: d.update(source_ref="https://linkedin.com/in/x"), "source_ref"),
])
def test_provenance_rules(syn: Path, change: Any, expected: str) -> None:
    edit(syn / "manifest.json", lambda d: d.update(provenance="mixed"))
    edit(syn / "resumes" / "ex2_r1.meta.json", change)
    errors = errors_of(syn)
    assert any(expected in e for e in errors), errors


def test_consented_document_with_complete_records_is_accepted(syn: Path) -> None:
    edit(syn / "manifest.json", lambda d: d.update(provenance="mixed"))
    edit(syn / "resumes" / "ex2_r1.meta.json", lambda d: d.update(
        provenance="consented_anonymised", consent_id="c-1a2b3c4d", author_role="candidate",
        anonymisation={"status": "completed", "checklist_version": "1.0", "completed_on": "2026-11-01",
                       "completed_by": "adj01"},
        retention={"delete_after": (date.today() + timedelta(days=365)).isoformat()}))
    assert errors_of(syn) == []


def test_real_employer_names_rejected(syn: Path) -> None:
    edit(syn / "annotations" / "ann01" / "resumes" / "ex2_r1.json",
         lambda d: d["roles"][0].update(organization_label="Google"))
    assert any("organization_label" in e for e in errors_of(syn))


def test_document_metadata_checks(tmp_path: Path) -> None:
    from docx import Document

    path = tmp_path / "resume.docx"
    document = Document()
    document.add_paragraph("Candidate (anonymised)")
    document.core_properties.author = "Real Person"
    document.save(str(path))
    errors, _ = privacy.file_metadata_findings(path)
    assert any("author" in e for e in errors)
    document.core_properties.author = ""
    document.core_properties.last_modified_by = ""
    document.save(str(path))
    assert privacy.file_metadata_findings(path)[0] == []


def test_real_datasets_must_still_be_git_ignored(syn: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ds, "is_git_ignored", lambda _: False)
    assert any("git-ignored" in e for e in errors_of(syn))


# --------------------------------------------------------------------------- #
# Blinded workflow
# --------------------------------------------------------------------------- #
def _with_person(root: Path, person: str, roles: list[str]) -> None:
    edit(root / "manifest.json", lambda d: d["people"].append({"id": person, "roles": roles}))


def test_packet_is_blind_to_other_labels_and_predictions(syn: Path, tmp_path: Path) -> None:
    _with_person(syn, "ann03", ["resume_annotator"])
    dataset, _ = ds.load_dataset(syn)
    assert dataset is not None
    packet = tmp_path / "packet"
    files = export_task(dataset, "resumes", "ann03", ["ex2_r1"], packet)
    names = sorted(p.name for p in files)
    assert names == ["README.txt", "ex2_r1.json", "ex2_r1.txt", "packet.json"]
    content = "\n".join(p.read_text() for p in files)
    for leak in ("ann01", "ann02", "adj01", "aspirational", "\"ats\"", "similarity", "Statistics\""):
        assert leak not in content, leak
    template = read(packet / "ex2_r1.json")
    assert template["skills"] == [] and template["record"]["status"] == "draft"
    assert template["text_sha256"] == ds.text_sha256((packet / "ex2_r1.txt").read_text())


def test_import_is_validated_immutable_and_audited(syn: Path, tmp_path: Path) -> None:
    _with_person(syn, "ann03", ["resume_annotator"])
    dataset, _ = ds.load_dataset(syn)
    assert dataset is not None
    packet = tmp_path / "packet"
    export_task(dataset, "resumes", "ann03", ["ex2_r2"], packet)
    record = read(packet / "ex2_r2.json")
    record["roles"].append({"title": "Intern", "start": "2024-06", "end": "2024-08", "employment_type": "intern"})
    write(packet / "ex2_r2.json", record)
    with pytest.raises(WorkflowError):
        import_task(dataset, packet)  # invalid record refused
    record["roles"] = [{"title": "Web Developer Intern", "organization_label": None, "start": "2024-06",
                        "end": "2024-08", "employment_type": "internship", "counts_as_experience": True}]
    record.update(experience_months=3)
    record["record"]["status"] = "submitted"
    write(packet / "ex2_r2.json", record)
    target = import_task(dataset, packet)[0]
    assert target == syn / "annotations" / "ann03" / "resumes" / "ex2_r2.json"
    last = audit.read(syn / audit.AUDIT_FILE)[-1]
    assert last["action"] == "import_annotation" and last["sha256"] == file_sha256(target)
    with pytest.raises(WorkflowError, match="immutable"):
        import_task(dataset, packet)
    dataset, report = ds.load_dataset(syn)
    assert report.ok, report.errors
    assert any("'ann03' is not among the adjudicated sources" in w for w in report.warnings)
    with pytest.raises(WorkflowError, match="already submitted"):
        export_task(dataset, "resumes", "ann03", ["ex2_r2"], tmp_path / "again")


def test_export_requires_registration_and_role(syn: Path, tmp_path: Path) -> None:
    dataset, _ = ds.load_dataset(syn)
    assert dataset is not None
    with pytest.raises(WorkflowError, match="not registered"):
        export_task(dataset, "resumes", "ann09", ["ex2_r1"], tmp_path / "a")
    with pytest.raises(WorkflowError, match="role 'job_annotator'"):
        export_task(dataset, "jobs", "rat01", ["ex2_j1"], tmp_path / "b")
    v1_dataset, _ = ds.load_dataset(V1)
    assert v1_dataset is not None
    with pytest.raises(WorkflowError, match="schema 2.0"):
        export_task(v1_dataset, "resumes", "ann01", ["ex_r1"], tmp_path / "c")


def test_rating_packet_round_trip(syn: Path, tmp_path: Path) -> None:
    _with_person(syn, "rat03", ["pair_rater"])
    dataset, _ = ds.load_dataset(syn)
    assert dataset is not None
    packet = tmp_path / "ratings"
    export_task(dataset, "pairs", "rat03", ["ex2_r1|ex2_j1", "ex2_r2|ex2_j1"], packet)
    assert sorted(p.name for p in (packet / "resumes").iterdir()) == ["ex2_r1.txt", "ex2_r2.txt"]
    content = (packet / "ratings.json").read_text()
    assert "rat01" not in content and "rat02" not in content
    data = read(packet / "ratings.json")
    for rating in data["ratings"]:
        rating.update(overall=2, skill_alignment=1, education_alignment=2, experience_alignment=1,
                      confidence="medium", rationale="Test rating.")
    write(packet / "ratings.json", data)
    with pytest.raises(WorkflowError):
        import_task(dataset, packet)  # still draft and not blind-confirmed
    data.update(status="submitted", blind_confirmed=True)
    write(packet / "ratings.json", data)
    import_task(dataset, packet)
    with pytest.raises(WorkflowError, match="immutable"):
        import_task(dataset, packet)
    dataset, report = ds.load_dataset(syn)
    assert report.ok, report.errors
    pair = next(p for p in dataset.pairs if p["resume_id"] == "ex2_r1")  # type: ignore[union-attr]
    assert sorted(r["rater"] for r in pair["ratings"]) == ["rat01", "rat02", "rat03"]


def test_adjudication_template_lists_disagreements(syn: Path) -> None:
    dataset, _ = ds.load_dataset(syn)
    assert dataset is not None
    template = adjudication_template(dataset, "resumes", "ex2_r1", "adj01")
    assert [d["field"] for d in template["record"]["decisions"]] == ["skills/Docker/contexts"]
    assert template["record"]["decisions"][0]["values"] == {"ann01": ["aspirational"], "ann02": ["used"]}
    with pytest.raises(WorkflowError, match="adjudicator"):
        adjudication_template(dataset, "resumes", "ex2_r1", "ann01")


# --------------------------------------------------------------------------- #
# Backward compatibility
# --------------------------------------------------------------------------- #
def test_v1_example_is_unchanged_and_still_frozen() -> None:
    dataset, report = ds.load_dataset(V1)
    assert report.ok, report.errors
    assert dataset is not None and dataset.schema_version == "1.0"
    assert ds.test_split_checksum(dataset) == dataset.manifest["splits"]["test"]["sha256"]
    if subprocess.run(["git", "rev-parse"], cwd=ROOT, capture_output=True).returncode == 0:
        diff = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", str(V1)], cwd=ROOT)
        assert diff.returncode == 0, "the schema 1.0 example must not be modified"


def test_v2_examples_and_v1_schemas_coexist() -> None:
    validators = ds.schema_validators()
    assert {"manifest", "resume", "job", "pairs", "common"} <= set(validators)
    assert {"manifest-v2", "resume-v2", "job-v2", "document-v2", "pairs-v2", "ratings-v2",
            "pair-adjudications-v2", "common-v2"} <= set(validators)


def test_unknown_schema_version_rejected(v2: Path) -> None:
    edit(v2 / "manifest.json", lambda d: d.update(schema_version="3.0"))
    assert any("unsupported schema_version" in e for e in errors_of(v2))
