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
from scripts.evaluation import agreement, audit, decisions  # noqa: E402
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
#: Marks "no duration_minutes key at all", as opposed to an explicit null.
_ABSENT = object()


def _with_duration(target: dict[str, Any], value: Any) -> None:
    """Set ``duration_minutes`` on ``target``, or remove the key when ``value`` is ``_ABSENT``."""
    target.pop("duration_minutes", None)
    if value is not _ABSENT:
        target["duration_minutes"] = value


def _stored_duration(target: dict[str, Any]) -> Any:
    return target.get("duration_minutes", _ABSENT)


def _same(stored: Any, value: Any) -> bool:
    """``stored`` is exactly ``value``: absent stays absent, null stays null, minutes stay minutes."""
    return stored is value if value is _ABSENT or value is None else stored == value


def _recite_ratings(root: Path, rater: str) -> None:
    """Point the pair adjudications at the current hashes of ``rater``'s rating entries."""
    hashes = {(r["resume_id"], r["job_id"]): rating_sha256(rater, r) for r in read(root / "ratings" / f"{rater}.json")["ratings"]}
    edit(root / "adjudicated" / "pairs.json", lambda d: [s.update(sha256=hashes[(o["resume_id"], o["job_id"])])
                                                         for o in d for s in o["sources"] if s["rater"] == rater])


# Owner implementation direction of 2026-11-10 (Q5): duration_minutes is optional under every guidelines
# version, a missing value is null or absent (never 0), and it never invalidates a submission. D16 stays Pending.
@pytest.mark.parametrize("version", ["2.0", "2.1"])
def test_submitted_records_are_valid_without_a_duration(syn21: Path, version: str) -> None:
    path = syn21 / "annotations" / "ann01" / "resumes" / "ex2_r1.json"
    for value in (_ABSENT, None, 35):
        edit(path, lambda d: (d["record"].update(guidelines_version=version), _with_duration(d["record"], value)))
        rehash_records(syn21)
        dataset, report = ds.load_dataset(syn21)
        assert report.errors == [], value
        # stored and loaded exactly as written: a missing duration is never turned into 0
        assert _same(_stored_duration(read(path)["record"]), value)
        assert _same(_stored_duration(dataset.individual[("resumes", "ex2_r1")]["ann01"]["record"]), value)  # type: ignore[union-attr]
    edit(path, lambda d: d["record"].update(duration_minutes=0))
    rehash_records(syn21)
    assert any("ann01/resumes/ex2_r1.json" in e and "'duration_minutes': 0" in e for e in errors_of(syn21))


def test_v20_and_draft_records_need_no_duration(syn21: Path) -> None:
    assert errors_of(syn21) == []  # every record is still 2.0
    draft = syn21 / "annotations" / "ann02" / "jobs" / "ex2_j2.json"
    _set_version(draft, "2.1", status="draft")
    (syn21 / "adjudicated" / "jobs" / "ex2_j2.json").unlink()
    rehash_records(syn21)
    assert not [e for e in errors_of(syn21) if "duration_minutes" in e]


@pytest.mark.parametrize("version", ["2.0", "2.1"])
def test_submitted_ratings_are_valid_without_a_duration(syn21: Path, version: str) -> None:
    path = syn21 / "ratings" / "rat01.json"
    for value in (_ABSENT, None, 5):
        edit(path, lambda d: (d.update(guidelines_version=version), [_with_duration(r, value) for r in d["ratings"]]))
        _recite_ratings(syn21, "rat01")
        assert errors_of(syn21) == [], value
        assert all(_same(_stored_duration(r), value) for r in read(path)["ratings"])
    edit(path, lambda d: d["ratings"][0].update(duration_minutes=0))
    _recite_ratings(syn21, "rat01")
    assert any("ratings/rat01.json" in e and "0 is less than the minimum of 1" in e for e in errors_of(syn21))


def test_adjudications_are_valid_with_or_without_a_duration(syn21: Path) -> None:
    record = syn21 / "adjudicated" / "resumes" / "ex2_r1.json"
    pairs = syn21 / "adjudicated" / "pairs.json"
    edit(pairs, lambda d: [o.update(guidelines_version="2.1") for o in d])
    for value in (_ABSENT, None, 12):
        edit(record, lambda d: _with_duration(d["record"], value))
        edit(pairs, lambda d: [_with_duration(o, value) for o in d])
        assert errors_of(syn21) == [], value
    edit(record, lambda d: d["record"].update(duration_minutes=0))
    assert any("adjudicated/resumes/ex2_r1.json" in e and "'duration_minutes': 0" in e for e in errors_of(syn21))
    edit(record, lambda d: _with_duration(d["record"], _ABSENT))
    edit(pairs, lambda d: d[0].update(duration_minutes=0))
    assert any("adjudicated/pairs.json" in e and "0 is less than the minimum of 1" in e for e in errors_of(syn21))


def test_v21_import_accepts_missing_null_and_recorded_durations(syn21: Path, tmp_path: Path) -> None:
    edit(syn21 / "manifest.json", lambda d: d["people"].extend([{"id": "ann03", "roles": ["resume_annotator"]},
                                                                {"id": "ann04", "roles": ["resume_annotator"]},
                                                                {"id": "rat03", "roles": ["pair_rater"]}]))
    dataset, _ = ds.load_dataset(syn21)
    assert dataset is not None
    cases = {"ex2_r1": _ABSENT, "ex2_r2": None, "ex2_r3": 30}
    packet = tmp_path / "packet"
    export_task(dataset, "resumes", "ann03", list(cases), packet)
    for item, value in cases.items():
        template = packet / f"{item}.json"
        assert read(template)["record"]["duration_minutes"] is None  # 2.1 templates offer the field, empty
        edit(template, lambda d: (d["record"].update(status="submitted"), _with_duration(d["record"], value)))
    assert import_task(dataset, packet)
    for item, value in cases.items():
        assert _same(_stored_duration(read(syn21 / "annotations" / "ann03" / "resumes" / f"{item}.json")["record"]), value), item
    # a recorded 0 is invalid, so it can never stand in for a missing duration
    zero = tmp_path / "zero"
    export_task(dataset, "resumes", "ann04", ["ex2_r1"], zero)
    edit(zero / "ex2_r1.json", lambda d: d["record"].update(status="submitted", duration_minutes=0))
    with pytest.raises(WorkflowError, match="'duration_minutes': 0"):
        import_task(dataset, zero)
    assert not (syn21 / "annotations" / "ann04").exists()
    # pair ratings: submitted with a null and an absent duration
    rated = read(syn21 / "ratings" / "rat01.json")["ratings"][:2]
    keys = [f"{r['resume_id']}|{r['job_id']}" for r in rated]
    pairs = tmp_path / "pairs"
    export_task(dataset, "pairs", "rat03", keys, pairs)
    assert all(r["duration_minutes"] is None for r in read(pairs / "ratings.json")["ratings"])

    def fill(d: dict[str, Any]) -> None:
        d.update(status="submitted", blind_confirmed=True)
        by_key = {f"{r['resume_id']}|{r['job_id']}": r for r in rated}
        for rating in d["ratings"]:
            rating.update({k: v for k, v in by_key[f"{rating['resume_id']}|{rating['job_id']}"].items()
                           if k != "duration_minutes"})
        d["ratings"][1].pop("duration_minutes")
    edit(pairs / "ratings.json", fill)
    assert import_task(dataset, pairs)
    stored = read(syn21 / "ratings" / "rat03.json")["ratings"]
    assert stored[0]["duration_minutes"] is None and "duration_minutes" not in stored[1]


def test_duration_never_affects_agreement_or_evaluation(syn21: Path) -> None:
    def results() -> tuple[dict[str, Any], dict[str, Any]]:
        dataset, report = ds.load_dataset(syn21)
        assert report.ok, report.errors
        run = evaluate(dataset, "dev")  # type: ignore[arg-type]
        # every section except the run metadata and the supplementary duration coverage itself
        return agreement.compute(dataset), {k: v for k, v in run.items() if k not in ("meta", "duration_coverage")}

    before = results()
    for path in syn21.glob("annotations/*/*/*.json"):
        edit(path, lambda d: d["record"].update(duration_minutes=45))
    rehash_records(syn21)
    for path in syn21.glob("ratings/*.json"):
        edit(path, lambda d: [r.update(duration_minutes=7) for r in d["ratings"]])
        _recite_ratings(syn21, path.stem)
    edit(syn21 / "adjudicated" / "pairs.json", lambda d: [o.update(duration_minutes=3) for o in d])
    for path in syn21.glob("adjudicated/*/*.json"):
        edit(path, lambda d: d["record"].update(duration_minutes=9))
    assert results() == before  # agreement figures, targets, metrics and relevance scores are identical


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
