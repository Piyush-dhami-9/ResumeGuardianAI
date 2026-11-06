"""Dictionary-based skill extraction backed by ``skills_database.csv``."""

from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from src.config import SKILLS_DB_PATH, ScoringPolicy
from src.utils.exceptions import ResumeGuardianError
from src.utils.logger import get_logger

logger = get_logger(__name__)

_REQUIRED_COLUMNS = {"skill", "category"}

#: Phrases that mark a job-description line / section as optional.
_PREFERRED_MARKERS = re.compile(
    r"\b(preferred|nice[\s-]to[\s-]have|bonus|a plus|is a plus|desirable|"
    r"good to have|optional|advantageous|not required)\b",
    re.IGNORECASE,
)
_REQUIRED_MARKERS = re.compile(
    r"\b(required|requirements|must[\s-]have|minimum qualifications|"
    r"basic qualifications|what you need|you have|essential)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Skill:
    """A canonical skill and the regex patterns that detect it."""

    name: str
    category: str
    patterns: tuple[re.Pattern[str], ...]

    def count_in(self, text: str) -> int:
        """Number of non-overlapping mentions of this skill in ``text``."""
        spans: set[tuple[int, int]] = set()
        for pattern in self.patterns:
            for match in pattern.finditer(text):
                if not any(s <= match.start() < e for s, e in spans):
                    spans.add(match.span())
        return len(spans)


@dataclass(frozen=True)
class JobSkill:
    """A skill requested by the job, with its importance weight."""

    name: str
    category: str
    required: bool
    weight: float


@dataclass
class SkillAnalysis:
    """Comparison of resume skills against job skills.

    Attributes:
        matched: Job skills found in the resume.
        missing: Job skills absent from the resume.
        additional: Resume skills the job did not ask for.
        job_skills: Every job skill with its importance.
        resume_counts: Mention count of each skill in the resume.
        categories: Skill name → category for every skill seen.
    """

    matched: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    additional: list[str] = field(default_factory=list)
    job_skills: dict[str, JobSkill] = field(default_factory=dict)
    resume_counts: dict[str, int] = field(default_factory=dict)
    categories: dict[str, str] = field(default_factory=dict)

    @property
    def weighted_coverage(self) -> float:
        """Importance-weighted share (0–1) of job skills present in the resume."""
        total = sum(js.weight for js in self.job_skills.values())
        if total == 0:
            return 0.0
        return sum(self.job_skills[name].weight for name in self.matched) / total

    @property
    def missing_required(self) -> list[str]:
        """Missing skills that the job lists as required."""
        return [s for s in self.missing if self.job_skills[s].required]

    @property
    def missing_preferred(self) -> list[str]:
        """Missing skills that the job lists as preferred / nice-to-have."""
        return [s for s in self.missing if not self.job_skills[s].required]

    def by_category(self, names: list[str]) -> dict[str, list[str]]:
        """Group skill names by category."""
        groups: dict[str, list[str]] = {}
        for name in names:
            groups.setdefault(self.categories.get(name, "Other"), []).append(name)
        return groups


def _term_pattern(term: str, case_sensitive: bool) -> re.Pattern[str]:
    """Compile a boundary-aware regex for one skill term.

    Standard ``\\b`` boundaries fail on terms such as ``C++`` or ``.NET``, so
    custom look-arounds are used. Spaces/hyphens inside a term are matched
    flexibly (``machine-learning`` == ``machine learning``).
    """
    body = r"[\s\-]+".join(re.escape(part) for part in re.split(r"[\s\-]+", term.strip()))
    if case_sensitive:
        # Stricter boundaries for ambiguous short names ("R&D", "C-level", "R. Smith").
        return re.compile(rf"(?<![\w+#@.&/\-]){body}(?![\w+#&\-]|\.)")
    return re.compile(rf"(?<![\w+#@]){body}(?![\w+#]|\.[a-z0-9])", re.IGNORECASE)


class SkillDatabase:
    """Load and index the CSV skills vocabulary."""

    def __init__(self, path: Path | str = SKILLS_DB_PATH) -> None:
        """Load the database.

        Args:
            path: Location of ``skills_database.csv``.

        Raises:
            ResumeGuardianError: If the file is missing or malformed.
        """
        self.path = Path(path)
        self.skills: tuple[Skill, ...] = self._load()
        logger.info("Loaded %d skills from %s", len(self.skills), self.path.name)

    def _load(self) -> tuple[Skill, ...]:
        """Parse the CSV into :class:`Skill` objects."""
        if not self.path.is_file():
            raise ResumeGuardianError(f"Skills database not found: {self.path}")
        with self.path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames or not _REQUIRED_COLUMNS <= set(reader.fieldnames):
                raise ResumeGuardianError(
                    f"Skills database must contain columns {sorted(_REQUIRED_COLUMNS)}"
                )
            skills: dict[str, Skill] = {}
            for row in reader:
                name = (row.get("skill") or "").strip()
                if not name:
                    continue
                case_sensitive = (row.get("case_sensitive") or "").strip().lower() in {"yes", "true", "1"}
                aliases = [a.strip() for a in (row.get("aliases") or "").split("|") if a.strip()]
                patterns = [_term_pattern(name, case_sensitive)]
                # Aliases of case-sensitive skills are long enough to match case-insensitively.
                patterns += [_term_pattern(alias, False) for alias in aliases]
                skills[name.lower()] = Skill(name, (row.get("category") or "Other").strip(), tuple(patterns))
        return tuple(skills.values())

    @property
    def categories(self) -> list[str]:
        """Sorted list of distinct categories."""
        return sorted({skill.category for skill in self.skills})

    def __len__(self) -> int:
        """Number of skills in the database."""
        return len(self.skills)


@lru_cache(maxsize=4)
def load_skill_database(path: str = str(SKILLS_DB_PATH)) -> SkillDatabase:
    """Return a cached :class:`SkillDatabase` (compiling ~600 regexes once)."""
    return SkillDatabase(path)


class SkillExtractor:
    """Extract skills from text and compare resume skills with job skills."""

    def __init__(self, database: SkillDatabase | Path | str | None = None,
                 policy: ScoringPolicy | None = None) -> None:
        """Create the extractor.

        Args:
            database: A :class:`SkillDatabase` or a path to the CSV file.
            policy: Weights for required vs. preferred job skills.
        """
        if isinstance(database, SkillDatabase):
            self.database = database
        else:
            self.database = load_skill_database(str(database or SKILLS_DB_PATH))
        self.policy = policy or ScoringPolicy()

    def extract(self, text: str) -> Counter[str]:
        """Return ``Counter({skill_name: mention_count})`` for ``text``."""
        counts: Counter[str] = Counter()
        for skill in self.database.skills:
            hits = skill.count_in(text)
            if hits:
                counts[skill.name] = hits
        return counts

    def extract_job_skills(self, job_text: str) -> dict[str, JobSkill]:
        """Extract job skills and classify each as required or preferred.

        A skill is *preferred* only if every line mentioning it sits under a
        "preferred / nice to have" heading or contains such a phrase; any
        required mention wins.
        """
        skills = {s.name: s for s in self.database.skills}
        required: dict[str, bool] = {}
        in_preferred_block = False
        for line in job_text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            is_heading = self._looks_like_heading(stripped)
            if is_heading and _PREFERRED_MARKERS.search(stripped):
                in_preferred_block = True
            elif is_heading and (_REQUIRED_MARKERS.search(stripped) or stripped.endswith(":")):
                in_preferred_block = False
            line_preferred = in_preferred_block or bool(_PREFERRED_MARKERS.search(stripped))
            for name, count in self.extract(stripped).items():
                if count:
                    required[name] = required.get(name, False) or not line_preferred
        return {
            name: JobSkill(
                name=name,
                category=skills[name].category,
                required=is_required,
                weight=self.policy.required_skill_weight if is_required else self.policy.preferred_skill_weight,
            )
            for name, is_required in required.items()
        }

    @staticmethod
    def _looks_like_heading(line: str) -> bool:
        """Heuristic: short, non-bullet line ending in ':' or without sentence punctuation."""
        if line.startswith(("-", "*", "•")) or len(line.split()) > 6:
            return False
        return line.endswith(":") or line.isupper() or not re.search(r"[.,;]", line)

    def analyze(self, resume_text: str, job_text: str) -> SkillAnalysis:
        """Compare resume skills with job skills.

        Args:
            resume_text: Raw (unpreprocessed) resume text.
            job_text: Raw job-description text.

        Returns:
            A :class:`SkillAnalysis`. Lists are ordered by importance then name.
        """
        resume_counts = self.extract(resume_text)
        job_skills = self.extract_job_skills(job_text)

        def order(name: str) -> tuple[bool, str]:
            return (not job_skills[name].required, name.lower())

        matched = sorted((s for s in job_skills if s in resume_counts), key=order)
        missing = sorted((s for s in job_skills if s not in resume_counts), key=order)
        additional = sorted((s for s in resume_counts if s not in job_skills),
                            key=lambda s: (-resume_counts[s], s.lower()))
        categories = {s.name: s.category for s in self.database.skills
                      if s.name in resume_counts or s.name in job_skills}
        return SkillAnalysis(matched, missing, additional, job_skills, dict(resume_counts), categories)
