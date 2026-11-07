"""Metamorphic robustness checks: no ground truth needed.

Each check applies a transformation to a real input and compares the
application's output with the original under a stated invariant. Tolerances
are fixed here *before* looking at results and are never tuned to pass.

Used by ``tests/test_metamorphic.py`` (pass/fail) and by
``python -m scripts.evaluation.metamorphic`` (Markdown table of current results).
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from typing import Any

from src.config import DATA_DIR
from src.nlp.sections import detect_heading
from src.parser.parser import DocumentParser
from src.pipeline import AnalysisResult, ResumeAnalyzer

#: ATS points allowed to differ for content-identical inputs (score rounding).
EXACT_TOLERANCE = 0.1
#: Replacing skills with database aliases should barely move the score.
ALIAS_TOLERANCE = 2.0
#: Pasting the job description into a resume adds no evidence of ability.
STUFFING_MAX_GAIN = 2.0
#: ~150 words of unrelated personal content should not cost more than this.
FILLER_MAX_LOSS = 5.0
#: Listing one extra skill the job does not ask for should cost at most this.
EXTRA_SKILL_MAX_LOSS = 1.0

#: Fixed "today" for every check, so recorded measurements are reproducible on any
#: date ("- Present" roles and graduation years are judged as of this day).
REFERENCE_DATE = date(2026, 11, 7)

#: Matched resume/job sample pairs used as inputs.
SAMPLE_PAIRS: dict[str, tuple[str, str]] = {
    "data_scientist": ("resume_data_scientist.txt", "job_data_scientist.txt"),
    "web_developer": ("resume_web_developer.docx", "job_full_stack.docx"),
    "ml_engineer": ("resume_ml_engineer.pdf", "job_ml_engineer.pdf"),
}

FILLER = (
    "Additional information\n"
    "Outside work I volunteer every weekend at a community garden, where I help plan seasonal "
    "planting and organise seed swaps with neighbours. I have completed two marathons and enjoy "
    "long-distance cycling along the coast during summer holidays. I am an enthusiastic home cook "
    "who experiments with regional recipes from southern Italy and Kerala, and I host a monthly "
    "dinner club for friends. I play chess in a local club and occasionally travel to weekend "
    "tournaments. I also enjoy landscape photography, birdwatching in wetland reserves, reading "
    "historical fiction, and learning to play the acoustic guitar. Last year I walked a section of "
    "an old pilgrimage route and wrote a short travel diary about the villages, food and people I "
    "met along the way."
)


@dataclass(frozen=True)
class Snapshot:
    """The parts of an analysis the invariants compare."""

    ats: float
    similarity: float
    skill_coverage: float
    matched: tuple[str, ...]
    resume_skills: tuple[str, ...]
    education: float
    highest_degree: str | None
    experience: float
    experience_months: int

    @classmethod
    def of(cls, result: AnalysisResult) -> Snapshot:
        return cls(result.ats.overall, round(result.similarity.score, 4),
                   round(result.skills.weighted_coverage, 4), tuple(result.skills.matched),
                   tuple(sorted(result.skills.resume_counts)), result.education.score,
                   result.education.highest_level, result.experience.score,
                   result.experience.timeline_months)

    def summary(self) -> dict[str, Any]:
        return {"ats": self.ats, "similarity": self.similarity, "skills": self.skill_coverage,
                "education": self.education, "experience_months": self.experience_months}


@dataclass(frozen=True)
class Outcome:
    """Result of one metamorphic check."""

    check: str
    sample: str
    transformation: str
    invariant: str
    baseline: Snapshot
    transformed: Snapshot
    holds: bool
    detail: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def ats_delta(self) -> float:
        return round(self.transformed.ats - self.baseline.ats, 1)


# --------------------------------------------------------------------------- #
# Inputs
# --------------------------------------------------------------------------- #
@lru_cache(maxsize=1)
def analyzer() -> ResumeAnalyzer:
    """One analyzer for all checks, fixed to :data:`REFERENCE_DATE`."""
    from scripts.evaluation.harness import analyzer_as_of

    return analyzer_as_of(REFERENCE_DATE)


@lru_cache(maxsize=None)
def sample_texts(sample: str) -> tuple[str, str]:
    """(resume text, job text) for a sample pair, as the app extracts them."""
    resume_file, job_file = SAMPLE_PAIRS[sample]
    parser = DocumentParser()
    return (parser.parse(DATA_DIR / "resumes" / resume_file).text,
            parser.parse(DATA_DIR / "jobs" / job_file).text)


def analyse(resume: str, job: str) -> Snapshot:
    """Analyse texts with the unchanged application pipeline."""
    return Snapshot.of(analyzer().analyze_text(resume, job))


# --------------------------------------------------------------------------- #
# Transformations (pure text -> text)
# --------------------------------------------------------------------------- #
def _sections(text: str) -> list[list[str]]:
    """Split into blocks: the header, then one block per heading (heading first)."""
    blocks: list[list[str]] = [[]]
    for line in text.split("\n"):
        if detect_heading(line):
            blocks.append([line])
        else:
            blocks[-1].append(line)
    return blocks


def reverse_bullets_within_sections(text: str) -> str:
    """Reverse each run of consecutive bullet lines (role grouping is kept)."""
    out: list[str] = []
    run: list[str] = []
    for line in text.split("\n") + [""]:
        if line.lstrip().startswith(("-", "•", "*")):
            run.append(line)
            continue
        out += reversed(run)
        run = []
        out.append(line)
    return "\n".join(out[:-1])


def reverse_section_order(text: str) -> str:
    """Keep the header first and reverse the order of the sections."""
    header, *sections = _sections(text)
    return "\n".join(header + [line for block in reversed(sections) for line in block])


def move_section_first(text: str, heading: str) -> str:
    """Move the section introduced by ``heading`` to directly after the header."""
    header, *sections = _sections(text)
    chosen = [b for b in sections if b[0].strip().upper() == heading.upper()]
    rest = [b for b in sections if b not in chosen]
    return "\n".join(header + [line for block in chosen + rest for line in block])


def duplicate(text: str) -> str:
    """The whole resume twice."""
    return f"{text}\n\n{text}"


def stuff_job_description(resume: str, job: str) -> str:
    """Append the job description's text to the resume (keyword stuffing)."""
    return f"{resume}\n\n{job}"


def add_filler(resume: str) -> str:
    """Append ~150 words of unrelated personal content."""
    return f"{resume}\n\n{FILLER}"


def substitute(text: str, mapping: dict[str, str]) -> str:
    """Replace whole-word occurrences according to ``mapping``."""
    for old, new in mapping.items():
        text = re.sub(rf"(?<![\w.]){re.escape(old)}(?![\w])", new, text)
    return text


def add_to_skills_line(resume: str, skill: str) -> str:
    """Append ``skill`` to the first line of the Skills section."""
    lines = resume.split("\n")
    for index, line in enumerate(lines):
        if detect_heading(line) == "skills" and index + 1 < len(lines):
            lines[index + 1] = f"{lines[index + 1].rstrip()}, {skill}"
            return "\n".join(lines)
    raise ValueError("resume has no Skills section")


FORMATTING_VARIANTS: dict[str, Callable[[str], str]] = {
    "bullets '-' -> '•'": lambda t: re.sub(r"(?m)^- ", "• ", t),
    "bullets '-' -> '*'": lambda t: re.sub(r"(?m)^- ", "* ", t),
    "extra blank lines, tabs, trailing spaces": lambda t: "\n\n".join(f"\t{line}   " for line in t.split("\n")),
    "CRLF line endings": lambda t: t.replace("\n", "\r\n"),
    "Title-case headings": lambda t: "\n".join(line.title() if detect_heading(line) else line
                                               for line in t.split("\n")),
}


def docx_round_trip(text: str) -> str:
    """Write ``text`` as a .docx (one paragraph per line) and extract it again."""
    from docx import Document

    document = Document()
    for line in text.split("\n"):
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return DocumentParser().parse(buffer.getvalue(), "resume.docx").text


def move_degree_to_summary(resume: str) -> str:
    """Move the degree line from EDUCATION into SUMMARY; keep EDUCATION with coursework only."""
    lines = resume.split("\n")
    degree_index = next(i for i, line in enumerate(lines) if line.startswith("B.Tech"))
    degree = lines.pop(degree_index)
    lines.insert(degree_index, "Relevant coursework: algorithms, databases")
    summary = next(i for i, line in enumerate(lines) if detect_heading(line) == "summary")
    lines.insert(summary + 1, degree)
    return "\n".join(lines)


def move_first_role_to_projects(resume: str) -> str:
    """Move the first dated role line into the PROJECTS section."""
    lines = resume.split("\n")
    role_index = next(i for i, line in enumerate(lines) if re.search(r"\b(19|20)\d{2}\s*-", line)
                      and "|" in line)
    role = lines.pop(role_index)
    projects = next(i for i, line in enumerate(lines) if detect_heading(line) == "projects")
    lines.insert(projects + 1, role)
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Checks
# --------------------------------------------------------------------------- #
def _equal(a: Snapshot, b: Snapshot) -> bool:
    return (abs(a.ats - b.ats) <= EXACT_TOLERANCE and a.matched == b.matched
            and a.education == b.education and a.experience_months == b.experience_months)


def check_equivalence(sample: str, name: str, transform: Callable[[str], str],
                      description: str) -> Outcome:
    """Content-preserving transformation: score and components must not change."""
    resume, job = sample_texts(sample)
    base, new = analyse(resume, job), analyse(transform(resume), job)
    return Outcome(name, sample, description,
                   f"|ΔATS| ≤ {EXACT_TOLERANCE}; matched skills, education score and "
                   "experience months unchanged", base, new, _equal(base, new))


def check_formatting(sample: str, variant: str) -> Outcome:
    """Formatting-only change."""
    return check_equivalence(sample, "formatting", FORMATTING_VARIANTS[variant],
                             f"Formatting only: {variant}")


def check_stuffing(sample: str) -> Outcome:
    """Pasting the job text into the resume should not raise the score."""
    resume, job = sample_texts(sample)
    base, new = analyse(resume, job), analyse(stuff_job_description(resume, job), job)
    return Outcome("keyword_stuffing", sample, "Append the full job description to the resume",
                   f"ΔATS ≤ +{STUFFING_MAX_GAIN} (no new evidence of ability)", base, new,
                   new.ats - base.ats <= STUFFING_MAX_GAIN)


def check_filler(sample: str) -> Outcome:
    """Unrelated personal content should not change skills or cost many points."""
    resume, job = sample_texts(sample)
    base, new = analyse(resume, job), analyse(add_filler(resume), job)
    return Outcome("unrelated_filler", sample, "Append ~150 words of unrelated personal content",
                   f"Resume skills unchanged and ΔATS ≥ −{FILLER_MAX_LOSS}", base, new,
                   new.resume_skills == base.resume_skills and base.ats - new.ats <= FILLER_MAX_LOSS)


ALIASES: dict[str, dict[str, str]] = {
    "data_scientist": {"Scikit-learn": "sklearn", "PyTorch": "torch", "Hugging Face": "huggingface"},
    "web_developer": {"PostgreSQL": "postgres", "React": "reactjs", "Node.js": "nodejs"},
    "ml_engineer": {"Kubernetes": "k8s", "PostgreSQL": "postgres", "Apache Airflow": "airflow"},
}


def check_alias_skills(sample: str) -> Outcome:
    """Database aliases must be recognised as the same skills."""
    resume, job = sample_texts(sample)
    base, new = analyse(resume, job), analyse(substitute(resume, ALIASES[sample]), job)
    return Outcome("alias_skills", sample, f"Replace skills with database aliases: {ALIASES[sample]}",
                   "Matched skills and skill coverage unchanged", base, new,
                   new.matched == base.matched and new.skill_coverage == base.skill_coverage)


def check_alias_score(sample: str) -> Outcome:
    """Aliases should also leave the overall score nearly unchanged."""
    resume, job = sample_texts(sample)
    base, new = analyse(resume, job), analyse(substitute(resume, ALIASES[sample]), job)
    return Outcome("alias_score", sample, f"Replace skills with database aliases: {ALIASES[sample]}",
                   f"|ΔATS| ≤ {ALIAS_TOLERANCE}", base, new, abs(new.ats - base.ats) <= ALIAS_TOLERANCE)


def check_required_skill_addition(sample: str) -> Outcome:
    """Adding a missing required skill must never lower the score."""
    resume, job = sample_texts(sample)
    result = analyzer().analyze_text(resume, job)
    skill = result.skills.missing_required[0]
    base, new = Snapshot.of(result), analyse(add_to_skills_line(resume, skill), job)
    return Outcome("required_skill_addition", sample, f"Add missing required skill '{skill}' to Skills",
                   "Skill coverage increases and ΔATS ≥ 0", base, new,
                   new.skill_coverage > base.skill_coverage and new.ats >= base.ats, extra={"skill": skill})


def check_extra_skill_addition(sample: str) -> Outcome:
    """A skill the job does not ask for must not change coverage or cost much."""
    resume, job = sample_texts(sample)
    base, new = analyse(resume, job), analyse(add_to_skills_line(resume, "Haskell"), job)
    return Outcome("extra_skill_addition", sample, "Add unrequested skill 'Haskell' to Skills",
                   f"Skill coverage unchanged and ΔATS ≥ −{EXTRA_SKILL_MAX_LOSS}", base, new,
                   new.skill_coverage == base.skill_coverage and base.ats - new.ats <= EXTRA_SKILL_MAX_LOSS)


def check_degree_outside_education(sample: str = "data_scientist") -> Outcome:
    """A degree stated in the Summary should still be recognised."""
    resume, job = sample_texts(sample)
    base, new = analyse(resume, job), analyse(move_degree_to_summary(resume), job)
    return Outcome("degree_in_summary", sample,
                   "Move the degree line into SUMMARY; EDUCATION keeps only coursework",
                   "Highest degree still detected (same education score)", base, new,
                   new.highest_degree == base.highest_degree and new.education == base.education)


def check_role_in_projects(sample: str = "data_scientist") -> Outcome:
    """Dated lines under PROJECTS are not employment (documented acceptable behaviour)."""
    resume, job = sample_texts(sample)
    base, new = analyse(resume, job), analyse(move_first_role_to_projects(resume), job)
    return Outcome("role_in_projects", sample, "Move the first dated role line into PROJECTS",
                   "Experience months do not increase (project dates are not employment)",
                   base, new, new.experience_months <= base.experience_months)


def run_all() -> list[Outcome]:
    """Every check on every applicable sample."""
    outcomes: list[Outcome] = []
    for sample in SAMPLE_PAIRS:
        outcomes.append(check_equivalence(sample, "bullet_reorder", reverse_bullets_within_sections,
                                          "Reverse bullet order within each role/section"))
        outcomes.append(check_equivalence(sample, "section_reorder", reverse_section_order,
                                          "Reverse the order of sections (headings kept)"))
        outcomes.append(check_equivalence(sample, "education_first",
                                          lambda t: move_section_first(t, "EDUCATION"),
                                          "Move EDUCATION before all other sections"))
        outcomes.append(check_equivalence(sample, "duplicate", duplicate, "Resume content duplicated"))
        outcomes += [check_formatting(sample, v) for v in FORMATTING_VARIANTS]
        outcomes.append(check_equivalence(sample, "docx_round_trip", docx_round_trip,
                                          "Same text delivered as DOCX instead of plain text"))
        outcomes += [check_stuffing(sample), check_filler(sample), check_alias_skills(sample),
                     check_alias_score(sample), check_required_skill_addition(sample),
                     check_extra_skill_addition(sample)]
    outcomes += [check_degree_outside_education(), check_role_in_projects()]
    return outcomes


def markdown_table(outcomes: list[Outcome]) -> str:
    """Current results as a Markdown table."""
    rows = ["| Check | Sample | Transformation | Invariant | Baseline ATS | Transformed ATS | ΔATS | Holds |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    rows += [f"| {o.check} | {o.sample} | {o.transformation} | {o.invariant} | {o.baseline.ats} | "
             f"{o.transformed.ats} | {o.ats_delta:+} | {'yes' if o.holds else '**no**'} |" for o in outcomes]
    return "\n".join(rows)


if __name__ == "__main__":
    print(markdown_table(run_all()))
