"""Guidelines 2.2 (draft): the owner directions for D11a, D7g and D7i.

The tests re-derive every worked example from the rule as the guideline states it, and check that
the guideline text gives the same result. They also check that 2.1 is preserved byte for byte, that
nothing outside the three directed rules changed, and that the directions approved no decision
(only D17 and the separately approved D23 are Approved). No label,
document or pilot item is generated: the example values are the fictional ones printed in the
guideline itself.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_guidelines_v21 import V21_SHA256, _score, _score_table  # noqa: E402

from scripts.evaluation import agreement, decisions  # noqa: E402
from scripts.evaluation.records import file_sha256, responsibility_only_problems  # noqa: E402

EVAL = ROOT / "eval"
CURRENT = (EVAL / "guidelines.md").read_text(encoding="utf-8")
V21 = (EVAL / "guidelines-v2.1.md").read_text(encoding="utf-8")
RULES = CURRENT.split("\n## Changes from v")[0]


def section(text: str, start: str, end: str | None) -> str:
    body = text.split(start, 1)[1]
    return body.split(end, 1)[0] if end else body


def table_after(text: str, header: str) -> list[list[str]]:
    """Body rows of the Markdown table whose header line is ``header``."""
    lines = text.split(header, 1)[1].lstrip("\n").splitlines()
    rows = []
    for line in lines[1:]:  # lines[0] is the --- separator
        line = line.strip()
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip("|").split("|")])
    return rows


# --------------------------------------------------------------------------- #
# Versioning: 2.1 preserved, only the directed rules changed
# --------------------------------------------------------------------------- #
def test_v21_is_preserved_byte_for_byte() -> None:
    assert file_sha256(EVAL / "guidelines-v2.1.md") == V21_SHA256
    assert V21.startswith("# Annotation guidelines, v2.1\n") and "### 8.1" not in V21
    assert CURRENT.startswith("# Annotation guidelines, v2.2\n")
    assert "[`guidelines-v2.1.md`](guidelines-v2.1.md)" in CURRENT.split("\n## 0.", 1)[0]


#: The one §0 sentence changed after 2.2 was drafted, by the owner's implementation direction of
#: 2026-11-10 (Q5): duration_minutes is optional under every version. D16 stays Pending.
D16_V21 = ("divide the batch time evenly, and record at least 1. Import and validation refuse a submitted\n"
           "  2.1 record without it.")
D16_NOW = ("divide the batch time evenly, and record at least 1. The field is optional under every\n"
           "  guidelines version: leave it `null` if you did not time an item, never 0. A missing duration\n"
           "  does not invalidate a submission.")


def test_sections_outside_the_directions_are_unchanged() -> None:
    # sections 0-5 (including the §3 level table, D7c) and 7 are word for word as in 2.1,
    # apart from the single D16 duration sentence in §0
    for start, end in (("\n## 0.", "\n## 6."), ("\n## 7.", "\n## 8.")):
        expected = section(V21, start, end)
        if start == "\n## 0.":
            assert expected.count(D16_V21) == 1
            expected = expected.replace(D16_V21, D16_NOW)
        assert section(CURRENT, start, end) == expected, start
    # §6.4 and the pilot protocol bullets of §8 are unchanged; §8.1 is new
    assert section(CURRENT, "\n### 6.4", "\n## 7.") == section(V21, "\n### 6.4", "\n## 7.")
    assert section(CURRENT, "\n## 8.", "\n### 8.1") == section(V21, "\n## 8.", "\n## Changes")


def test_score_thresholds_are_unchanged() -> None:
    def rows(text: str) -> list[str]:
        table = section(text, "\n### 6.2", "\n**Worked example")
        return [line for line in table.splitlines() if line.startswith("| **")]
    assert rows(CURRENT) == rows(V21) and len(rows(CURRENT)) == 5
    assert _score_table() == {4: ("all met", 0.80, 1.00, "met"), 3: ("all met", 0.60, 0.75, "met or partly met"),
                              2: ("at most one missing", 0.30, 0.40, "any")}


def test_directed_rules_stay_provisional_and_nothing_is_approved() -> None:
    markers = set(re.findall(r"provisional\W{1,3}(D\d+[a-z]?)\b", RULES, flags=re.IGNORECASE))
    assert {"D11a", "D7g", "D7i"} <= markers
    assert set(re.findall(r"approved, (D\d+[a-z]?)", RULES)) == {"D17"}
    assert "None is approved" in CURRENT.split("\n## Changes from v2.1", 1)[1]


def test_register_records_directions_not_approvals() -> None:
    register = decisions.register()
    # the 2.2 directions approve nothing; D23 was added and approved separately by the owner on 2026-11-09, amended 2026-11-10
    approved = {"D17", "D23"}
    assert {d for d, status in register.items() if status.startswith("Approved")} == approved
    assert register["D17"] == "Approved 2026-11-08 (owner)"
    assert register["D23"] == "Approved 2026-11-10 (owner)"
    assert all(register[d] == "Pending" for d in register if d not in approved)
    assert len(register) == 38  # the 37 decisions of 2.2, plus D23
    text = (EVAL / "DECISIONS.md").read_text(encoding="utf-8")
    intro = text.split("## Register", 1)[0]
    assert "D11a, D7g and" in intro and "D7i" in intro and "not\nan approval" in intro
    for decision in ("D7g", "D7i", "D11a"):
        review = text.split(f"\n**{decision}.", 1)[1].split("\n**D", 1)[0]
        assert "*Owner direction (2026-11-08, drafted in guidelines 2.2" in review and "not an approval" in review
    dependencies = text.split("## Dependencies of the guidelines 2.2 directions", 1)[1].split("## Review", 1)[0]
    for link in ("D7g → D7f", "D7g → D7i", "D7i → D7c"):
        assert f"**{link}.**" in dependencies


# --------------------------------------------------------------------------- #
# D11a: agreement targets and experience agreement
# --------------------------------------------------------------------------- #
def experience_agreement(figures: list[tuple[int | None, int | None]]) -> tuple[int, int, int]:
    """(agreeing, denominator, jointly unquantifiable), as §8.1 defines them."""
    agreeing = sum(a is not None and b is not None and abs(a - b) <= 3 for a, b in figures)
    joint = sum(a is None and b is None for a, b in figures)
    return agreeing, len(figures) - joint, joint


#: §8.1 worked example: R1-R6 differ by 0-2 months; R7 by exactly 3; R8 by 6; R9 one-sided; R10 joint.
EXAMPLE = [(24, 24), (36, 37), (12, 14), (48, 46), (60, 61), (6, 6), (30, 33), (24, 30), (18, None), (None, None)]


def test_targets_are_the_proposed_values() -> None:
    rows = table_after(section(RULES, "### 8.1", None), "| Measure | Target | Reported as |")
    targets = {measure.split(" (")[0]: target for measure, target, _ in rows}
    assert targets == {"Skill F1 between annotators": "≥ 0.80", "Context agreement": "≥ 0.85",
                       "Importance agreement": "≥ 0.85", "Education agreement": "≥ 0.90",
                       "Experience within ±3 months": "≥ 80 %",
                       "Pair ordinal Krippendorff's α": "≥ 0.67"}
    assert all(reported for _, _, reported in rows)  # every target says what counts are shown


def test_experience_classes_follow_the_direction() -> None:
    rows = table_after(section(RULES, "### 8.1", None), "| The two figures | Class | In the denominator | Agrees |")
    classes = {r[1]: (r[2], r[3]) for r in rows}
    assert classes["miss (one-sided missing)"] == ("yes", "no")  # counted, never excluded
    assert classes["jointly unquantifiable"] == ("no", "—")
    assert experience_agreement([(10, 13)]) == (1, 1, 0) and experience_agreement([(10, 14)]) == (0, 1, 0)
    assert experience_agreement([(10, None)]) == (0, 1, 0) and experience_agreement([(None, 10)]) == (0, 1, 0)
    assert experience_agreement([(None, None)]) == (0, 0, 1)


def test_experience_worked_example() -> None:
    agreeing, denominator, joint = experience_agreement(EXAMPLE)
    assert (agreeing, denominator, joint) == (7, 9, 1) and agreeing / denominator < 0.80
    dropped = [f for f in EXAMPLE if None not in f]  # the excluded reading: one-sided silently dropped
    assert experience_agreement(dropped)[:2] == (7, 8) and 7 / 8 >= 0.80
    example = section(RULES, "**Worked example (fictional, D11a).**", None)
    assert "**7 of 9 (77.8 %)**" in example and "**not met**" in example
    assert "**1 of 10** resumes" in example and "7 of 8 (87.5 %)" in example
    assert f"{7 / 9:.1%}".replace("%", " %") == "77.8 %"


def test_d11a_figure_is_derivable_from_the_current_agreement_report() -> None:
    """DECISIONS.md D11a: the figure is derivable from agreement.py's fields (not yet reported directly)."""
    def record(months: int | None) -> dict[str, object]:
        return {"skills": [], "education": [], "experience_months": months, "stated_years": None}
    docs = [(f"r{i}", {"ann01": record(a), "ann02": record(b)}) for i, (a, b) in enumerate(EXAMPLE, 1)]
    pair = agreement.resume_agreement(docs)["by_annotator_pair"]["ann01~ann02"]
    months = pair["experience"]["experience_months"]
    one_sided = pair["experience"]["experience_months_missing_for_one"]
    derived = (round(months["within_3"] * months["n"]), months["n"] + one_sided, pair["documents"] - months["n"] - one_sided)
    assert derived == experience_agreement(EXAMPLE)


# --------------------------------------------------------------------------- #
# D7g: the non-core denominator
# --------------------------------------------------------------------------- #
def other_required(mentions: list[dict[str, object]], core: set[str], resume: set[str]) -> tuple[int, int]:
    """(met, denominator) for "other required skills met", as §6.1 defines it."""
    importance: dict[str, str] = {}
    for m in mentions:  # §5: any required mention -> required; otherwise preferred; otherwise negated
        current = importance.get(str(m["skill"]))
        rank = {"required": 0, "preferred": 1, "negated": 2}
        if current is None or rank[str(m["importance"])] < rank[current]:
            importance[str(m["skill"])] = str(m["importance"])
    others = {s for s, i in importance.items() if i == "required"} - core
    return len(others & resume), len(others)


def _m(skill: str, importance: str, responsibility_only: bool = False) -> dict[str, object]:
    return {"skill": skill, "importance": importance, **({"responsibility_only": True} if responsibility_only else {})}


#: The "Backend Developer" job of the second §6.2 example, one entry per mention.
JOB = [_m("Python", "required"), _m("SQL", "required"), _m("Docker", "required"), _m("SQL", "required"),
       _m("Kubernetes", "required", True), _m("Kubernetes", "required", True), _m("Redis", "preferred"),
       _m("Java", "negated")]
RESUME = {"Python", "SQL", "Kubernetes", "Redis"}


def test_example_job_is_a_valid_d7f_tagging() -> None:
    assert responsibility_only_problems(JOB) == []


def test_denominator_worked_example() -> None:
    rows = _score_table()
    met, total = other_required(JOB, {"Python"}, RESUME)
    assert (met, total) == (2, 3)
    assert _score(rows, 0, met / total, 4 / 3, "met") == 3
    # the readings the rule excludes
    without_duty_only = [m for m in JOB if not m.get("responsibility_only")]
    assert other_required(without_duty_only, {"Python"}, RESUME) == (1, 2)
    assert _score(rows, 0, 1 / 2, 4 / 3, "met") == 2
    mentions = [m for m in JOB if m["importance"] == "required" and m["skill"] != "Python"]
    assert (sum(m["skill"] in RESUME for m in mentions), len(mentions)) == (4, 5)
    assert _score(rows, 0, 4 / 5, 4 / 3, "met") == 4
    # "Kubernetes Engineer": Kubernetes becomes core and leaves the count
    assert other_required(JOB, {"Python", "Kubernetes"}, RESUME) == (1, 2)
    # no other required skills: 100 %
    assert other_required([_m("Python", "required"), _m("Redis", "preferred")], {"Python"}, set()) == (0, 0)
    assert "if the job has no other required skills, the share is 100 %" in section(RULES, "### 6.1", "### 6.2")


def test_denominator_example_text_matches_the_rule() -> None:
    example = section(RULES, "**Worked example: responsibility-only skills", "\n### 6.3")
    counted = {skill: counted_as for skill, _, counted_as in table_after(example, "| Skill | Mentions | Counted as |")}
    assert set(counted) == {m["skill"] for m in JOB}
    assert counted["Python"].startswith("core") and counted["Redis"].startswith("preferred")
    assert counted["Java"].startswith("negated")
    for skill in ("SQL", "Kubernetes"):
        assert "**one** skill" in counted[skill]
    assert "responsibility-only" in counted["Kubernetes"]
    assert "**2 of 3 = 66.7 %**" in example and "**Score 3.**" in example
    assert "1 of 2 = 50 %, so score 2" in example and "4 of 5 mentions =\n  80 %, so score 4" in example


# --------------------------------------------------------------------------- #
# D7i: PGDM / PGPM equivalence
# --------------------------------------------------------------------------- #
def pgdm_equivalent(two_year_stated: bool, aicte: str | None) -> bool:
    """§6.3: either condition, with the approval scoped to the programme or its awarding institution."""
    return two_year_stated or aicte in {"programme", "institution"}


#: The facts of each §6.3 worked-example row, keyed by the start of its "Resume says" cell.
FACTS = {"\"Two-year PGDM": (True, None), "\"PGPM, Institute C": (False, "programme"),
         "\"PGDM in Marketing": (False, None), "\"B.Tech, College E": (False, "unrelated")}


def test_equivalence_rule_text() -> None:
    table = section(RULES, "### 6.3", "### 6.4")
    (row,) = [r for r in table_after(table, "| Candidate's qualification (as written) | Meets a requirement for | Only when |")
              if r[0] == "PGDM / PGPM"]
    assert row[1] == "MBA, or a Master's in management or business"
    assert "**at least one**" in row[2] and "AICTE approval of that PGDM/PGPM programme or of the institution" in row[2]
    assert "Approval of a different programme or institution does not count" in table
    assert "**Evidence is required.**" in table and "`level: Diploma`" in table
    # D7c: the annotation table is untouched; equivalence never changes the label
    assert "| PG Diploma, PGDM, PGPM | Diploma (record the wording in `qualification_label`) |" in RULES
    assert "**Labels are never changed for equivalence (provisional, D7c, D7i).**" in RULES


def test_equivalence_worked_examples() -> None:
    table = section(RULES, "**Worked examples (fictional, D7i).**", "### 6.4")
    rows = table_after(table, "| Resume says | Condition shown | Equivalence | Education |")
    assert len(rows) == len(FACTS) == 4
    for says, _, equivalence, education in rows:
        (facts,) = [f for prefix, f in FACTS.items() if says.startswith(prefix)]
        expected = pgdm_equivalent(*facts)
        assert equivalence == ("established" if expected else "not established"), says
        assert education.startswith("met" if expected else "not met; `confidence: \"low\"`"), says
    assert pgdm_equivalent(True, "unrelated") and pgdm_equivalent(False, "institution")  # either condition alone
    # education not met caps the score at 2, as the example states
    rows_ = _score_table()
    assert _score(rows_, 0, 1.0, 2.0, "not met") == 2
    assert "the score is at most 2" in table
