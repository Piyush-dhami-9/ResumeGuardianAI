"""Regression tests for defects found in the Phase 2 audit (NLP accuracy).

Each test documents a confirmed defect. They were written *before* the fixes
and failed against commit 7e6c48f.
"""

from __future__ import annotations

from datetime import date

import pytest

from src.config import ScoringPolicy
from src.nlp.extractor import SkillExtractor
from src.nlp.preprocess import TextPreprocessor
from src.nlp.profile_extractor import EducationExtractor, ExperienceExtractor

TODAY = date(2026, 11, 6)


@pytest.fixture(scope="module")
def extractor() -> SkillExtractor:
    """Skill extractor backed by the bundled database."""
    return SkillExtractor()


# =========================================================================== #
# Task 1: ambiguous skills. Every ambiguous skill has positive and negative cases.
# =========================================================================== #
AMBIGUOUS_CASES: dict[str, tuple[list[str], list[str]]] = {
    "React": (
        ["Built the UI in React and Redux.", "Frontend developer (React, TypeScript)", "- React"],
        ["Able to react to feedback quickly.", "React to customer escalations within an hour."],
    ),
    "Flask": (
        ["Built REST APIs with Flask.", "Python, Flask, Django", "Flask microservices on AWS"],
        ["Lab work with a glass flask.", "Brought a flask of coffee to the offsite."],
    ),
    "Ruby": (
        ["Scripting in Ruby and Python.", "Languages: Ruby, Go, Java"],
        ["Ruby Patel, Hiring Manager.", "Contact: Ruby Sharma"],
    ),
    "Swift": (
        ["Built iOS apps in Swift.", "Swift, Kotlin, Java", "Mobile developer using Swift and SwiftUI"],
        ["Swift delivery of features.", "Ensured swift resolution of support tickets."],
    ),
    "Go": (
        ["Built microservices in Go and Python.", "Languages: Go, Rust, C++",
         "Backend services written in Go.", "Migrated from Python to Go to cut latency."],
        ["Ready to Go to market fast.", "Led the go-to-market launch.",
         "Planned the go-live for the new CRM."],
    ),
    "Docker": (  # via the ambiguous alias "containers"
        ["Deployed services in containers on Kubernetes."],
        ["Shipping containers logistics.", "Managed 40 shipping containers per week."],
    ),
    "Computer Networks": (  # via the ambiguous alias "networking"
        ["Networking: TCP/IP, DNS, routing", "Studied computer networking and protocols."],
        ["Social networking events.", "Professional networking at industry meetups."],
    ),
    "C": (
        ["Programming in C and C++.", "Languages: C, Java, Python", "Embedded firmware written in C."],
        ["Grade: C", "Earned a C in chemistry.", "Reported to C-suite executives.",
         "Vitamin C supplements."],
    ),
    "R": (
        ["Statistical analysis in R and Python.", "Languages: R, SQL, Python"],
        ["Ruby R. Patel", "Managed the R&D budget."],
    ),
    "Apache Spark": (  # via the ambiguous alias "spark"
        ["Built ETL jobs in Spark and Airflow.", "Big data: Spark, Hadoop, Kafka"],
        ["Spark curiosity in students.", "Helped spark a culture of learning.",
         "Helped spark adoption of Python across teams."],
    ),
    "Hive": (
        ["Queried data in Hive and Presto.", "Hadoop, Hive, HDFS"],
        ["The office was a hive of activity."],
    ),
    "Rust": (
        ["Systems programming in Rust.", "Languages: Rust, Go, C++"],
        ["Removed rust from old machinery."],
    ),
    "Dart": (
        ["Cross-platform apps in Dart and Flutter."],
        ["Won the office dart tournament."],
    ),
    "Excel": (
        ["Built financial models in Excel.", "Proficient in Excel and SQL."],
        ["Excel at building relationships with clients.", "I excel at sales."],
    ),
    "Monitoring": (
        ["Set up monitoring and alerting with Prometheus and Grafana."],
        ["Monitoring patient vitals in the ICU."],
    ),
}

_POSITIVES = [(skill, text) for skill, (pos, _) in AMBIGUOUS_CASES.items() for text in pos]
_NEGATIVES = [(skill, text) for skill, (_, neg) in AMBIGUOUS_CASES.items() for text in neg]


@pytest.mark.parametrize(("skill", "text"), _POSITIVES)
def test_ambiguous_skill_positive(extractor: SkillExtractor, skill: str, text: str) -> None:
    """Legitimate technical mentions of ambiguous skills are still detected."""
    assert skill in extractor.extract(text), text


@pytest.mark.parametrize(("skill", "text"), _NEGATIVES)
def test_ambiguous_skill_negative(extractor: SkillExtractor, skill: str, text: str) -> None:
    """Everyday-English uses of ambiguous skill names are not detected."""
    assert skill not in extractor.extract(text), text


def test_ambiguous_skills_are_flagged_in_database(extractor: SkillExtractor) -> None:
    """Every skill covered above is marked ambiguous in the CSV (not deleted)."""
    flagged = {s.name for s in extractor.database.skills if s.ambiguous_patterns}
    assert set(AMBIGUOUS_CASES) <= flagged


def test_skills_section_context_accepts_ambiguous_terms(extractor: SkillExtractor) -> None:
    """Inside a Skills section, ambiguous names count even without other cues."""
    assert {"Swift", "Ruby"} <= set(extractor.extract("SKILLS\nSwift and Ruby"))
    assert not {"Swift", "Ruby"} & set(extractor.extract("SUMMARY\nSwift and Ruby"))


@pytest.mark.parametrize(("text", "expected", "absent"), [
    ("Node.js", {"Node.js"}, {"JavaScript"}),
    ("Built APIs in Node.js and Express.js", {"Node.js", "Express.js"}, {"JavaScript"}),
    ("Frontend in Vue.js", {"Vue.js"}, {"JavaScript"}),
    ("JavaScript and Node.js", {"JavaScript", "Node.js"}, set()),
    ("Strong JS skills", {"JavaScript"}, set()),
])
def test_js_alias_collision(extractor: SkillExtractor, text: str, expected: set[str],
                            absent: set[str]) -> None:
    """The 'js' alias must not fire inside framework names such as node.js."""
    found = set(extractor.extract(text))
    assert expected <= found
    assert not absent & found


# =========================================================================== #
# Task 2: required vs. preferred classification
# =========================================================================== #
def _importance(extractor: SkillExtractor, job: str) -> dict[str, str]:
    """Map skill → 'req' / 'pref' for a job description."""
    return {n: "req" if s.required else "pref" for n, s in extractor.extract_job_skills(job).items()}


@pytest.mark.parametrize(("job", "expected"), [
    ("Preferred:\n- Kubernetes\n\nWhat you'll do\n- Write Python and SQL daily",
     {"Kubernetes": "pref", "Python": "req", "SQL": "req"}),
    ("Use Python and AWS. Terraform nice to have.",
     {"Python": "req", "AWS": "req", "Terraform": "pref"}),
    ("Nice to have\nKubernetes\nTerraform",
     {"Kubernetes": "pref", "Terraform": "pref"}),
    ("Python is required; Docker is a plus.",
     {"Python": "req", "Docker": "pref"}),
    ("PREFERRED QUALIFICATIONS\n- Spark\nRESPONSIBILITIES\n- Build ETL pipelines in SQL",
     {"Apache Spark": "pref", "SQL": "req", "ETL": "req"}),
    ("Bonus: experience with Rust or Go.",
     {"Rust": "pref", "Go": "pref"}),
    ("Nice to have:\n- Kubernetes\n- Python is required for all roles",
     {"Kubernetes": "pref", "Python": "req"}),
    ("Requirements:\n- Python and SQL\n\nNice to have:\n- Docker\n- Kubernetes is a plus",
     {"Python": "req", "SQL": "req", "Docker": "pref", "Kubernetes": "pref"}),
])
def test_required_vs_preferred_context(extractor: SkillExtractor, job: str,
                                       expected: dict[str, str]) -> None:
    """Each skill is classified by its own sentence and section."""
    assert _importance(extractor, job) == expected


# =========================================================================== #
# Task 3: education
# =========================================================================== #
@pytest.fixture()
def education() -> EducationExtractor:
    """Education extractor with a fixed reference date."""
    return EducationExtractor(today=TODAY)


@pytest.mark.parametrize("job", [
    "No degree required.",
    "Degree not required; equivalent experience welcome.",
    "A college degree is not necessary for this role.",
])
def test_no_degree_required(education: EducationExtractor, job: str) -> None:
    """An explicit 'no degree required' is not a Bachelor requirement."""
    result = education.analyze("Self-taught developer", job)
    assert result.required_level is None
    assert result.no_degree_required is True
    assert result.score == ScoringPolicy().education_unspecified_no_evidence


@pytest.mark.parametrize(("job", "accepted", "required"), [
    ("BS/MS in Computer Science", ["Master", "Bachelor"], "Bachelor"),
    ("MS/PhD in Machine Learning", ["Doctorate", "Master"], "Master"),
    ("B.Sc./M.Sc. in Statistics", ["Master", "Bachelor"], "Bachelor"),
])
def test_slash_degree_alternatives(education: EducationExtractor, job: str,
                                   accepted: list[str], required: str) -> None:
    """'BS/MS' accepts both levels; the minimum is the requirement."""
    result = education.analyze("EDUCATION\nBS in Computer Science", job)
    assert result.job_degrees == accepted
    assert result.required_level == required


def test_bs_satisfies_bs_ms_requirement(education: EducationExtractor) -> None:
    """A BS candidate fully meets a 'BS/MS in CS' requirement."""
    result = education.analyze("EDUCATION\nBS in Computer Science", "BS/MS in Computer Science")
    assert result.score == 1.0


@pytest.mark.parametrize(("job", "required", "preferred"), [
    ("Bachelor's degree required. PhD a plus.", "Bachelor", ["Doctorate"]),
    ("Master's degree preferred.", None, ["Master"]),
    ("Preferred qualifications:\n- Master's in CS\nRequirements:\n- Bachelor's in CS",
     "Bachelor", ["Master"]),
])
def test_required_vs_preferred_education(education: EducationExtractor, job: str,
                                         required: str | None, preferred: list[str]) -> None:
    """Preferred degrees are tracked separately from the requirement."""
    result = education.analyze("EDUCATION\nB.Tech in Computer Science, 2014 - 2018", job)
    assert result.required_level == required
    assert result.preferred_degrees == preferred


@pytest.mark.parametrize("resume", [
    "EDUCATION\nPursuing B.Tech in CSE (expected 2027)",
    "EDUCATION\nB.Tech in Computer Science, XYZ University, 2023 - 2027",
    "EDUCATION\nB.Tech in Computer Science (in progress)",
    "EDUCATION\nBachelor of Science, 2024 - Present",
])
def test_pursuing_degree_not_completed(education: EducationExtractor, resume: str) -> None:
    """Degrees in progress are reported as pursuing, not completed."""
    result = education.analyze(resume, "Bachelor's degree required")
    assert result.highest_level is None
    assert result.pursuing_degrees == ["Bachelor"]
    assert result.score < 1.0
    assert any("progress" in line.lower() or "pursuing" in line.lower()
               for line in result.explanation)


def test_completed_and_pursuing_together(education: EducationExtractor) -> None:
    """A completed BS with an in-progress MS counts the BS only."""
    result = education.analyze(
        "EDUCATION\nM.S. in Computer Science (expected 2027)\nB.S. in Computer Science, 2016 - 2020",
        "Master's degree required")
    assert result.highest_level == "Bachelor"
    assert result.pursuing_degrees == ["Master"]


def test_completed_degree_with_past_dates(education: EducationExtractor) -> None:
    """Past graduation dates still count as completed."""
    result = education.analyze("EDUCATION\nB.Tech in Computer Science, 2017 - 2021",
                                "Bachelor's degree required")
    assert result.highest_level == "Bachelor"
    assert result.pursuing_degrees == []


# =========================================================================== #
# Task 4: experience
# =========================================================================== #
@pytest.fixture()
def experience() -> ExperienceExtractor:
    """Experience extractor with a fixed reference date."""
    return ExperienceExtractor(today=TODAY)


def _months(extractor: ExperienceExtractor, line: str) -> float:
    """Timeline length in months for a single experience line."""
    return extractor.analyze(f"EXPERIENCE\n{line}", "").timeline_months


def test_claim_does_not_override_timeline(experience: ExperienceExtractor) -> None:
    """A 12-year claim with 2.4 documented years uses the documented timeline."""
    result = experience.analyze("Summary: 12+ years of experience.\nEXPERIENCE\nDev | 2024 - Present", "")
    assert result.resume_years == result.timeline_years
    assert result.stated_years == 12
    text = " ".join(result.explanation).lower()
    assert "12" in text and "discrepancy" in text


def test_claim_used_only_when_no_dated_roles(experience: ExperienceExtractor) -> None:
    """Without any dated roles, a stated figure is used and labelled unverified."""
    result = experience.analyze("5 years of experience in Python", "3+ years of experience")
    assert result.resume_years == 5
    assert "unverified" in " ".join(result.explanation).lower()


@pytest.mark.parametrize(("line", "months"), [
    # Month precision: both endpoint months are included.
    ("Dev | Jan 2019 - Dec 2020", 24),
    ("Dev | Jan 2019 - Jan 2021", 25),
    # Year-only endpoints map to mid-year (start = Jul, end = Jun).
    ("Dev | 2019 - 2021", 24),
    ("Dev | Mar 2019 - 2021", 28),
    ("Dev | 2024 - Present", 29),
    # New formats
    ("Dev | Jan '20 - Mar '22", 27),
    ("Dev | Jan ’20 – Mar ’22", 27),
    ("Dev | 2022-23", 12),
    ("Intern | Summer 2022", 3),
    ("Dev | Since 2020", 77),
    ("Dev | Since Mar 2021", 69),
    ("Dev | Sept 2020 - Present", 75),
    ("Dev | Fall 2021 - Spring 2022", 9),
])
def test_date_formats_and_policy(experience: ExperienceExtractor, line: str, months: int) -> None:
    """Every supported date format follows one inclusive-month policy."""
    assert _months(experience, line) == months


@pytest.mark.parametrize("line", [
    "Dev | Jan 2028 - Present",   # future start
    "Dev | 2027 - 2029",          # entirely in the future
    "Dev | 2021",                 # single year: ambiguous, no duration
    "Worked at Acme in 2021.",    # no range
    "Dev | Summer",               # season without year
])
def test_no_fabricated_experience(experience: ExperienceExtractor, line: str) -> None:
    """Future, missing or ambiguous dates produce no experience."""
    assert experience.analyze(f"EXPERIENCE\n{line}", "").timeline_years == 0


def test_same_year_year_only_range_is_bounded(experience: ExperienceExtractor) -> None:
    """'2021 - 2021' yields a small positive duration, never a negative one."""
    months = _months(experience, "Dev | 2021 - 2021")
    assert 1 <= months <= 12


def test_overlap_and_education_exclusion(experience: ExperienceExtractor) -> None:
    """Overlapping roles merge; education and project dates are excluded."""
    resume = ("EXPERIENCE\nA | Jan 2020 - Dec 2021\nB | Jun 2021 - Jun 2022\n"
              "PROJECTS\nHackathon | Jan 2015 - Dec 2015\n"
              "EDUCATION\nB.Tech | 2016 - 2020")
    result = experience.analyze(resume, "")
    assert result.timeline_months == 30  # Jan 2020 – Jun 2022


# =========================================================================== #
# Task 5: lemmatization consistency
# =========================================================================== #
@pytest.fixture(scope="module")
def pre() -> TextPreprocessor:
    """Default preprocessor."""
    return TextPreprocessor()


@pytest.mark.parametrize(("word", "lemma"), [
    ("models", "model"), ("studied", "study"), ("clusters", "cluster"),
    ("pipelines", "pipeline"), ("analyses", "analysis"), ("deployed", "deploy"),
])
def test_lemmatization_is_context_independent(pre: TextPreprocessor, word: str, lemma: str) -> None:
    """A word normalises the same way alone, in fragments and in sentences."""
    contexts = [word, f"ML {word}", f"Python {word}", f"We {word} them carefully.", f"- {word.title()}"]
    for text in contexts:
        assert lemma in pre.tokens(text), (text, pre.tokens(text))
        assert word not in pre.tokens(text) or word == lemma, (text, pre.tokens(text))


def test_audit_fragment_lemmatized(pre: TextPreprocessor) -> None:
    """The run-on fragment from the Phase 2 audit left 'models'/'studied' untouched."""
    tokens = pre.tokens("Led teams; analyses of data with pandas; Kubernetes clusters; "
                        "ML models; studied statistics; R and Go")
    assert {"model", "study", "analysis", "cluster"} <= set(tokens)
    assert not {"models", "studied", "analyses", "clusters"} & set(tokens)
    assert {"pandas", "kubernetes", "statistics", "data"} <= set(tokens)


def test_identifiers_survive_normalization(pre: TextPreprocessor) -> None:
    """Technical identifiers are not damaged by the lemmatizer fallback."""
    tokens = pre.tokens("pandas kubernetes aws data analytics jenkins keras devops C++ Node.js CI/CD")
    assert tokens == ["pandas", "kubernetes", "aws", "data", "analytics", "jenkins", "keras",
                      "devops", "cplusplus", "nodejs", "cicd"]


# =========================================================================== #
# Surfacing the new distinctions in reports / recommendations
# =========================================================================== #
def test_report_and_json_expose_new_fields() -> None:
    """Reports show in-progress and preferred degrees and the documented timeline."""
    import json

    from src.pipeline import ResumeAnalyzer
    from src.utils.report import build_json_report, build_markdown_report

    result = ResumeAnalyzer().analyze_text(
        "EDUCATION\nPursuing B.Tech in CSE (expected 2099)\nEXPERIENCE\nIntern | Summer 2022",
        "Bachelor's degree required. Master's preferred. Python required.")
    markdown = build_markdown_report(result)
    assert "In progress: Bachelor" in markdown
    assert "Preferred: Master" in markdown
    payload = json.loads(build_json_report(result))
    assert payload["education"]["pursuing_degrees"] == ["Bachelor"]
    assert payload["education"]["preferred_degrees"] == ["Master"]
    assert payload["experience"]["timeline_months"] == 3
    edu_recs = [r for r in result.recommendations.recommendations if r.area == "Education"]
    assert edu_recs and "in-progress" in edu_recs[0].trigger
