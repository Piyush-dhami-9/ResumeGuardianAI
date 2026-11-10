"""Guidelines 2.1 (synthetic-pilot draft): schema additions, validation rules, workflow and documents.

All datasets are temporary copies of the committed FICTIONAL v2 example. No labels are generated:
the tests only edit existing fictional fixture records to exercise the rules.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_evaluation_v2 import edit, errors_of, make_synthetic, read, rehash_records  # noqa: E402

from scripts import evaluate as cli  # noqa: E402
from scripts.evaluation import audit, decisions  # noqa: E402
from scripts.evaluation import dataset as ds  # noqa: E402
from scripts.evaluation.harness import evaluate  # noqa: E402
from scripts.evaluation.records import (  # noqa: E402
    file_sha256,
    guidelines_at_least,
    rating_sha256,
    responsibility_only_problems,
)
from scripts.evaluation.workflow import WorkflowError, export_task, import_task  # noqa: E402

EVAL = ROOT / "eval"
V1 = EVAL / "examples" / "illustrative"
V2 = EVAL / "examples" / "illustrative-v2"
#: guidelines-v2.0.md is the 2.0 text exactly as committed in 893b482; it must never change.
V20_SHA256 = "4acb7a17778287a46f9c8ad947513836a7b79a2756e0b8595e3812e46d97085f"
#: guidelines-v2.1.md is the 2.1 draft exactly as it stood before 2.2 was drafted; it must never change.
V21_SHA256 = "13d8a259678426a14fc881cbdee231511c3021a0ff5d93f52b5d7f513a970f6b"
#: The change log at the end of the current guidelines (it may quote superseded wording).
CHANGE_LOG = "\n## Changes from v"


@pytest.fixture(autouse=True)
def no_audit_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(audit.KEY_ENV, raising=False)


@pytest.fixture()
def syn21(tmp_path: Path) -> Path:
    """A synthetic copy whose manifest is at guidelines 2.1 and still accepts its 2.0 records."""
    root = make_synthetic(tmp_path / "syn")
    edit(root / "manifest.json", lambda d: d.update(guidelines_version="2.1", accepted_guidelines_versions=["2.0"]))
    return root


def _set_version(path: Path, version: str, **record: Any) -> None:
    edit(path, lambda d: d["record"].update(guidelines_version=version, **record))


# --------------------------------------------------------------------------- #
# Schemas: backward-compatible optional fields
# --------------------------------------------------------------------------- #
def test_new_fields_are_optional_and_typed() -> None:
    validators = ds.schema_validators()
    resume = read(V2 / "annotations" / "ann01" / "resumes" / "ex2_r1.json")
    assert not list(validators["resume-v2"].iter_errors(resume))  # no new field needed
    for value, ok in ((25, True), (None, True), (0, False), (481, False), ("25", False), (2.5, False)):
        candidate = {**resume, "record": {**resume["record"], "duration_minutes": value}}
        assert (not list(validators["resume-v2"].iter_errors(candidate))) is ok, value
    job = read(V2 / "annotations" / "ann01" / "jobs" / "ex2_j1.json")
    tagged = {**job, "skills": [{**job["skills"][0], "responsibility_only": True}, *job["skills"][1:]]}
    assert not list(validators["job-v2"].iter_errors(tagged))
    tagged["skills"][0]["responsibility_only"] = "yes"
    assert list(validators["job-v2"].iter_errors(tagged))
    ratings = read(V2 / "ratings" / "rat01.json")
    timed = {**ratings, "ratings": [{**ratings["ratings"][0], "duration_minutes": 4}, *ratings["ratings"][1:]]}
    assert not list(validators["ratings-v2"].iter_errors(timed))
    timed["ratings"][0]["duration_minutes"] = -1
    assert list(validators["ratings-v2"].iter_errors(timed))


def test_existing_examples_stay_valid_and_unchanged() -> None:
    for root in (V1, V2):
        dataset, report = ds.load_dataset(root)
        assert report.ok, report.errors
    assert all(read(p)["record"]["guidelines_version"] == "2.0" for p in V2.glob("annotations/*/*/*.json"))
    assert read(V2 / "manifest.json")["guidelines_version"] == "2.0"


def test_version_comparison() -> None:
    assert guidelines_at_least("2.1", "2.1") and guidelines_at_least("2.10", "2.1") and guidelines_at_least("3.0", "2.1")
    assert not guidelines_at_least("2.0", "2.1") and not guidelines_at_least("1.0", "2.1")


# --------------------------------------------------------------------------- #
# D16: annotation duration
# --------------------------------------------------------------------------- #
def test_submitted_v21_records_need_a_duration(syn21: Path) -> None:
    record = syn21 / "annotations" / "ann01" / "resumes" / "ex2_r1.json"
    _set_version(record, "2.1")
    rehash_records(syn21)
    assert any("ann01/resumes/ex2_r1.json" in e and "duration_minutes" in e for e in errors_of(syn21))
    _set_version(record, "2.1", duration_minutes=35)
    rehash_records(syn21)
    assert errors_of(syn21) == []


def test_v20_and_draft_records_need_no_duration(syn21: Path) -> None:
    assert errors_of(syn21) == []  # every record is still 2.0
    draft = syn21 / "annotations" / "ann02" / "jobs" / "ex2_j2.json"
    _set_version(draft, "2.1", status="draft")
    (syn21 / "adjudicated" / "jobs" / "ex2_j2.json").unlink()
    rehash_records(syn21)
    assert not [e for e in errors_of(syn21) if "duration_minutes" in e]


def test_submitted_v21_ratings_need_a_duration(syn21: Path) -> None:
    path = syn21 / "ratings" / "rat01.json"
    edit(path, lambda d: d.update(guidelines_version="2.1"))
    missing = [e for e in errors_of(syn21) if "duration_minutes" in e]
    assert len(missing) == len(read(path)["ratings"]) > 0
    edit(path, lambda d: [r.update(duration_minutes=5) for r in d["ratings"]])
    # the rating entries changed, so the pair adjudications must cite the new hashes
    hashes = {(r["resume_id"], r["job_id"]): rating_sha256("rat01", r) for r in read(path)["ratings"]}
    edit(syn21 / "adjudicated" / "pairs.json", lambda d: [s.update(sha256=hashes[(o["resume_id"], o["job_id"])])
                                                         for o in d for s in o["sources"] if s["rater"] == "rat01"])
    assert errors_of(syn21) == []


def test_v21_packets_carry_the_field_and_import_requires_it(syn21: Path, tmp_path: Path) -> None:
    edit(syn21 / "manifest.json", lambda d: d["people"].extend([{"id": "ann03", "roles": ["resume_annotator"]},
                                                                {"id": "rat03", "roles": ["pair_rater"]}]))
    dataset, _ = ds.load_dataset(syn21)
    assert dataset is not None
    packet = tmp_path / "packet"
    export_task(dataset, "resumes", "ann03", ["ex2_r2"], packet)  # type: ignore[arg-type]
    template = packet / "ex2_r2.json"
    assert read(template)["record"]["duration_minutes"] is None
    edit(template, lambda d: d["record"].update(status="submitted"))
    with pytest.raises(WorkflowError, match="duration_minutes"):
        import_task(dataset, packet)  # type: ignore[arg-type]
    edit(template, lambda d: d["record"].update(duration_minutes=30))
    assert import_task(dataset, packet)  # type: ignore[arg-type]
    pairs = tmp_path / "pairs"
    export_task(dataset, "pairs", "rat03", ["ex2_r1|ex2_j1"], pairs)  # type: ignore[arg-type]
    assert read(pairs / "ratings.json")["ratings"][0]["duration_minutes"] is None


def test_v20_packets_are_unchanged(tmp_path: Path) -> None:
    root = make_synthetic(tmp_path / "syn")
    edit(root / "manifest.json", lambda d: d["people"].append({"id": "ann03", "roles": ["resume_annotator"]}))
    dataset, _ = ds.load_dataset(root)
    export_task(dataset, "resumes", "ann03", ["ex2_r2"], tmp_path / "p")  # type: ignore[arg-type]
    assert "duration_minutes" not in read(tmp_path / "p" / "ex2_r2.json")["record"]


# --------------------------------------------------------------------------- #
# D7f: responsibility-only tag
# --------------------------------------------------------------------------- #
def _mention(skill: str, importance: str, tag: bool | None = None) -> dict[str, Any]:
    return {"skill": skill, "importance": importance, **({} if tag is None else {"responsibility_only": tag})}


def test_responsibility_only_rules() -> None:
    assert responsibility_only_problems([_mention("React", "required", True), _mention("React", "required", True),
                                         _mention("SQL", "required")]) == []
    partial = responsibility_only_problems([_mention("React", "required", True), _mention("React", "required")])
    assert len(partial) == 1 and "some mentions but not others" in partial[0]
    assert "every mention is required" in responsibility_only_problems([_mention("Docker", "preferred", True)])[0]


def test_responsibility_only_validated_in_job_records(syn21: Path) -> None:
    path = syn21 / "annotations" / "ann01" / "jobs" / "ex2_j1.json"
    record = read(path)
    preferred = next(m["skill"] for m in record["skills"] if m["importance"] == "preferred")
    edit(path, lambda d: [m.update(responsibility_only=True) for m in d["skills"] if m["skill"] == preferred])
    rehash_records(syn21)
    assert any("ann01/jobs/ex2_j1.json" in e and "every mention is required" in e for e in errors_of(syn21))


# --------------------------------------------------------------------------- #
# D19: disagreements recorded before adjudication; originals preserved
# --------------------------------------------------------------------------- #
def test_adjudication_must_resolve_every_disagreement(tmp_path: Path) -> None:
    root = make_synthetic(tmp_path / "syn")  # guidelines 2.0: the coverage rule applies to every version
    edit(root / "adjudicated" / "resumes" / "ex2_r1.json", lambda d: d["record"].update(decisions=[]))
    assert any("not resolved in record.decisions: skills/Docker/contexts" in e for e in errors_of(root))


def test_v21_adjudication_needs_a_logged_disagreement_list(syn21: Path, tmp_path: Path) -> None:
    adjudicated = syn21 / "adjudicated" / "resumes" / "ex2_r1.json"
    _set_version(adjudicated, "2.1")
    assert any("no disagreement list was recorded" in e for e in errors_of(syn21))
    _set_version(adjudicated, "2.0")
    assert cli.main(["adjudication-template", str(syn21), "resumes", "ex2_r1", "adj01",
                     "--out", str(tmp_path / "t.json")]) == 0
    (entry,) = [e for e in audit.read(syn21 / audit.AUDIT_FILE) if e["action"] == "record_disagreements"]
    assert entry["fields"] == ["skills/Docker/contexts"] and entry["id"] == "ex2_r1"
    assert {s["annotator"] for s in entry["sources"]} == {"ann01", "ann02"} and len(entry["disagreements_sha256"]) == 64
    _set_version(adjudicated, "2.1")
    assert errors_of(syn21) == []
    # the originals are untouched by templates and adjudication
    for person in ("ann01", "ann02"):
        source = syn21 / "annotations" / person / "resumes" / "ex2_r1.json"
        cited = {s["annotator"]: s["sha256"] for s in read(adjudicated)["record"]["sources"]}
        assert file_sha256(source) == cited[person]


def test_pair_scores_are_logged_before_adjudication(syn21: Path, tmp_path: Path) -> None:
    outcomes = read(syn21 / "adjudicated" / "pairs.json")
    removed = outcomes.pop(0)
    (syn21 / "adjudicated" / "pairs.json").write_text(json.dumps(outcomes, indent=2) + "\n")
    assert cli.main(["pair-adjudication-template", str(syn21), "adj01", "--out", str(tmp_path / "p.json")]) == 0
    (entry,) = [e for e in audit.read(syn21 / audit.AUDIT_FILE) if e["action"] == "record_pair_disagreements"]
    scores = entry["pairs"][f"{removed['resume_id']}|{removed['job_id']}"]
    assert set(scores) == {s["rater"] for s in removed["sources"]} and all(isinstance(v, int) for v in scores.values())


def test_illustrative_examples_are_not_written_by_templates(tmp_path: Path) -> None:
    before = (V2 / audit.AUDIT_FILE).read_bytes()
    assert cli.main(["adjudication-template", str(V2), "resumes", "ex2_r1", "adj01", "--out", str(tmp_path / "t.json")]) == 0
    assert (V2 / audit.AUDIT_FILE).read_bytes() == before


# --------------------------------------------------------------------------- #
# Reports and documents
# --------------------------------------------------------------------------- #
def test_v21_reports_list_pending_decisions(syn21: Path) -> None:
    dataset, _ = ds.load_dataset(syn21)
    notes = evaluate(dataset, "dev")["meta"]["limitations"]  # type: ignore[arg-type]
    assert any(n.startswith("Guidelines 2.1 apply provisional rules") and "D16" in n for n in notes)


def test_guideline_versions_are_preserved() -> None:
    assert (EVAL / "guidelines.md").read_text().startswith("# Annotation guidelines, v2.2\n")
    assert (EVAL / "guidelines-v2.1.md").read_text().startswith("# Annotation guidelines, v2.1\n")
    assert (EVAL / "guidelines-v2.0.md").read_text().startswith("# Annotation guidelines, v2.0\n")
    assert file_sha256(EVAL / "guidelines-v2.1.md") == V21_SHA256
    assert file_sha256(EVAL / "guidelines-v2.0.md") == V20_SHA256


def test_the_six_review_conflicts_are_resolved() -> None:
    text = (EVAL / "guidelines.md").read_text()
    rules = text.split(CHANGE_LOG)[0]  # the change log may quote the old wording
    # C1, C2: no resume rule depends on a target job
    assert "unless the job asks" not in rules and "target domain" not in rules
    assert "`Language: <name>`" in rules and "never from a job" in rules
    # C3: raters do not rely on hidden core marks
    assert "skills marked `core`" not in rules and "You do not see the job annotators' labels" in rules
    # C5: season-only dates; C6: the responsibility tag
    assert "Summer 2022" in rules and "Summer = June–August" in rules and "`responsibility_only: true`" in rules


def _score_table() -> dict[int, tuple[str, float, float, str]]:
    """The §6.2 rows as {score: (core, other share, experience ratio, education)}."""
    text = (EVAL / "guidelines.md").read_text().split("### 6.2", 1)[1].split("### 6.3", 1)[0]
    rows: dict[int, tuple[str, float, float, str]] = {}
    for score, core, other, ratio, education in re.findall(
            r"^\| \*\*(\d): [^|]+\*\* \| ([^|]+) \| ≥ (\d+) % \| ≥ ([\d.]+) \| ([^|]+) \|$", text, flags=re.MULTILINE):
        rows[int(score)] = (core.strip(), float(other) / 100, float(ratio), education.strip())
    return rows


def _score(rows: dict[int, tuple[str, float, float, str]], core_missing: int, other: float, ratio: float,
           education: str, any_skill_met: bool = True) -> int:
    """Apply the table as §6.2 states: the highest row that holds together with every row below it."""
    def holds(score: int) -> bool:
        if score == 1:
            return any_skill_met
        core, share, minimum, edu = rows[score]
        core_ok = core_missing == 0 if core == "all met" else core_missing <= 1
        edu_ok = edu == "any" or education == "met" or (edu == "met or partly met" and education == "partly met")
        return core_ok and other >= share and ratio >= minimum and edu_ok
    score = 0
    for candidate in (1, 2, 3, 4):
        if all(holds(s) for s in range(1, candidate + 1)):
            score = candidate
    return score


def test_rating_rows_are_nested_so_each_pair_has_one_score() -> None:
    rows = _score_table()
    assert set(rows) == {2, 3, 4}
    assert rows[4][1] > rows[3][1] > rows[2][1] and rows[4][2] > rows[3][2] > rows[2][2]
    # the review's worked example: core met, 3 of 4 others (75 %), 3 of 4 years, no degree requirement
    assert _score(rows, 0, 0.75, 0.75, "met") == 3
    # v2.0's overlap: 10 other skills with 2 missing (80 %), everything else met -> exactly one score
    assert _score(rows, 0, 0.80, 1.2, "met") == 4
    assert _score(rows, 1, 0.9, 2.0, "met") == 2  # a missing core skill caps the score at 2
    assert _score(rows, 0, 1.0, 0.3, "met") == 1  # experience below 40 %
    assert _score(rows, 3, 0.0, 0.0, "not met", any_skill_met=False) == 0


# --------------------------------------------------------------------------- #
# The register
# --------------------------------------------------------------------------- #
def test_register_dependencies_and_owner_proposals() -> None:
    text = (EVAL / "DECISIONS.md").read_text()
    register = decisions.register()
    approved = {"D17", "D23"}  # D23 added and approved by the owner on 2026-11-09, amended 2026-11-10
    assert len(register) == 38 and register["D17"] == "Approved 2026-11-08 (owner)"
    assert register["D23"] == "Approved 2026-11-10 (owner)"
    assert {status for d, status in register.items() if d not in approved} == {"Pending"}
    rows = {cells[0]: cells for cells in ([c.strip() for c in line.strip("|").split("|")]
                                          for line in text.splitlines() if line.startswith("| D"))}
    for decision, cells in rows.items():
        assert len(cells) == 7, decision
        dependencies = re.findall(r"D\d+[a-z]?(?:–D\d+[a-z]?)?", cells[5])
        assert cells[5] == "—" or dependencies, decision
        for dependency in dependencies:
            assert dependency.split("–")[0] in register, (decision, dependency)
    proposed = {d for d, cells in rows.items() if cells[2].startswith("*Owner proposal:*")}
    assert {"D1", "D2", "D4", "D5", "D6", "D7a", "D7b", "D7c", "D7d", "D7e", "D7f", "D7h",
            "D8", "D9", "D15", "D16", "D18", "D19"} == proposed
    # D7g and D7i were owner proposals and now carry owner directions (guidelines 2.2); D11a is a direction
    directed = {d for d, cells in rows.items() if cells[2].startswith("*Owner direction:*")}
    assert directed == {"D7g", "D7i", "D11a"}
    assert all("*Owner proposal:*" in rows[d][2] for d in ("D7g", "D7i"))
    assert "`2026-11-08`" in rows["D17"][2] and "explicit project-owner approval" in rows["D17"][2]
    assert "not an approval" in text and decisions.pending() == [d for d in register if d not in approved]


def test_pilot_reference_date_is_stated_consistently() -> None:
    rules = (EVAL / "guidelines.md").read_text().split(CHANGE_LOG)[0]
    assert "provisional, D17" not in rules
    section1 = rules.split("## 1. General", 1)[1].split("## 2.", 1)[0]
    section8 = rules.split("## 8. Pilot protocol", 1)[1]
    for section in (section1, section8):
        assert '`reference_date: "2026-11-08"`' in section
    dates = set(re.findall(r"20\d\d-\d\d-\d\d", section1 + section8))
    assert dates == {"2026-11-08"}  # no other pilot date anywhere in the protocol
