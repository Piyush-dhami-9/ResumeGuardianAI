"""Rule-based extraction of education level/field and years of experience."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from src.config import DEGREE_LEVELS, ScoringPolicy
from src.nlp.sections import split_sections
from src.utils.logger import get_logger

logger = get_logger(__name__)

# --------------------------------------------------------------------------- #
# Education
# --------------------------------------------------------------------------- #
_I = re.IGNORECASE
#: Degree level → patterns. Abbreviations are case-sensitive to avoid false
#: positives such as "MS Office" or "Scrum Master".
DEGREE_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "Doctorate": (
        re.compile(r"\b(ph\.?\s?d|doctorate|doctoral|doctor of philosophy)\b", _I),
    ),
    "Master": (
        re.compile(r"\bmaster'?s?\s+(of|in|degree)\b|\bmaster's\b|\bmasters\b", _I),
        re.compile(r"\b(M\.S\.|M\.Sc\.?|MSc|M\.Tech|MTech|MBA|M\.E\.|M\.Eng|MEng|MCA)(?![a-z])"),
        re.compile(r"\bMS\s+(in|of)\b"),
        re.compile(r"\bpost[\s-]?graduate degree\b", _I),
    ),
    "Bachelor": (
        re.compile(r"\bbachelor'?s?\b|\bundergraduate degree\b", _I),
        re.compile(r"\b(B\.S\.|B\.Sc\.?|BSc|B\.Tech|BTech|B\.E\.|B\.Eng|BEng|BCA|BBA|B\.A\.|B\.Com)(?![a-z])"),
        re.compile(r"\b(BS|BA|BE)\s+(in|of)\b"),
    ),
    "Associate": (
        re.compile(r"\bassociate'?s?\s+(degree|of)\b", _I),
    ),
    "Diploma": (
        re.compile(r"\bdiploma\b", _I),
    ),
    "High School": (
        re.compile(r"\b(high school|secondary school|higher secondary|ged)\b", _I),
        re.compile(r"\b(HSC|SSC|CBSE|12th grade|class xii)\b"),
    ),
}
#: A bare "degree" in a job description is interpreted as a bachelor's degree.
_GENERIC_DEGREE = re.compile(r"\b(degree|graduate)\b", _I)
_RELATED_FIELD = re.compile(r"\b(related|relevant|equivalent|similar|quantitative|technical)\s+(field|discipline|area|subject)", _I)

#: Field of study → pattern. ``stem`` marks fields accepted as "related".
FIELDS_OF_STUDY: dict[str, tuple[re.Pattern[str], bool]] = {
    "Computer Science": (re.compile(r"\bcomputer science\b|\bCSE\b|\bCS\b(?!\s*go)", _I), True),
    "Software Engineering": (re.compile(r"\bsoftware engineering\b", _I), True),
    "Computer Engineering": (re.compile(r"\bcomputer engineering\b", _I), True),
    "Information Technology": (re.compile(r"\binformation technology\b|\bB\.?Tech\.? IT\b", _I), True),
    "Information Systems": (re.compile(r"\binformation systems\b", _I), True),
    "Data Science": (re.compile(r"\bdata science\b|\bdata analytics\b", _I), True),
    "Artificial Intelligence": (re.compile(r"\bartificial intelligence\b|\bmachine learning\b", _I), True),
    "Statistics": (re.compile(r"\bstatistics\b", _I), True),
    "Mathematics": (re.compile(r"\b(mathematics|maths?|applied math)\b", _I), True),
    "Electrical Engineering": (re.compile(r"\belectrical\b", _I), True),
    "Electronics": (re.compile(r"\belectronics\b|\bECE\b", _I), True),
    "Mechanical Engineering": (re.compile(r"\bmechanical\b", _I), True),
    "Physics": (re.compile(r"\bphysics\b", _I), True),
    "Economics": (re.compile(r"\beconomics\b|\beconometrics\b", _I), True),
    "Business Administration": (re.compile(r"\bbusiness administration\b|\bMBA\b|\bmanagement\b", _I), False),
}


@dataclass
class EducationResult:
    """Education evidence and the resulting 0–1 match score."""

    resume_degrees: list[str] = field(default_factory=list)
    resume_fields: list[str] = field(default_factory=list)
    job_degrees: list[str] = field(default_factory=list)
    job_fields: list[str] = field(default_factory=list)
    required_level: str | None = None
    highest_level: str | None = None
    accepts_related_field: bool = False
    evidence: list[str] = field(default_factory=list)
    score: float = 0.0
    explanation: list[str] = field(default_factory=list)


def _degrees_in(text: str) -> list[str]:
    """Return degree levels mentioned in ``text`` (highest first)."""
    found = {level for level, patterns in DEGREE_PATTERNS.items() if any(p.search(text) for p in patterns)}
    return sorted(found, key=lambda lvl: DEGREE_LEVELS[lvl], reverse=True)


def _fields_in(text: str) -> list[str]:
    """Return fields of study mentioned in ``text``."""
    return [name for name, (pattern, _) in FIELDS_OF_STUDY.items() if pattern.search(text)]


class EducationExtractor:
    """Compare the candidate's education against the job's requirement."""

    def __init__(self, policy: ScoringPolicy | None = None) -> None:
        """Create the extractor with an optional scoring policy."""
        self.policy = policy or ScoringPolicy()

    @staticmethod
    def _resume_education_lines(resume_text: str) -> list[str]:
        """Lines describing the candidate's education.

        Uses the *Education* section when present; otherwise any line that
        mentions a degree (plus the line after it, which often holds the major).
        """
        sections = split_sections(resume_text)
        if sections.get("education"):
            return [ln for ln in sections["education"].splitlines() if ln.strip()]
        lines = resume_text.splitlines()
        picked: list[str] = []
        for index, line in enumerate(lines):
            if _degrees_in(line):
                picked.append(line)
                if index + 1 < len(lines) and lines[index + 1].strip():
                    picked.append(lines[index + 1])
        return picked

    def analyze(self, resume_text: str, job_text: str) -> EducationResult:
        """Extract education from both documents and score the match."""
        lines = self._resume_education_lines(resume_text)
        edu_text = "\n".join(lines)
        result = EducationResult(
            resume_degrees=_degrees_in(edu_text),
            resume_fields=_fields_in(edu_text),
            job_degrees=_degrees_in(job_text),
            accepts_related_field=bool(_RELATED_FIELD.search(job_text)),
            evidence=[ln.strip() for ln in lines if _degrees_in(ln)][:5] or lines[:3],
        )
        result.highest_level = result.resume_degrees[0] if result.resume_degrees else None

        if result.job_degrees:
            # "Bachelor's or Master's" → the minimum acceptable level is required.
            result.required_level = min(result.job_degrees, key=lambda lvl: DEGREE_LEVELS[lvl])
        elif _GENERIC_DEGREE.search(job_text):
            result.required_level = "Bachelor"
            result.explanation.append("Job mentions a 'degree' without a level; treated as Bachelor.")

        # Only look for fields in sentences that talk about degrees.
        degree_sentences = [s for s in re.split(r"(?<=[.;\n])", job_text)
                            if _degrees_in(s) or _GENERIC_DEGREE.search(s)]
        result.job_fields = _fields_in(" ".join(degree_sentences))
        result.score = self._score(result)
        return result

    def _score(self, r: EducationResult) -> float:
        """Combine degree-level and field-of-study evidence into a 0–1 score."""
        p = self.policy
        if r.required_level is None:
            if r.highest_level:
                r.explanation.append(
                    f"Job states no education requirement; resume lists a {r.highest_level} degree.")
                return p.education_unspecified_with_evidence
            r.explanation.append("Neither document specifies education; neutral credit applied.")
            return p.education_unspecified_no_evidence

        required = DEGREE_LEVELS[r.required_level]
        achieved = DEGREE_LEVELS.get(r.highest_level or "", 0)
        level_score = 1.0 if achieved >= required else achieved / required
        if r.highest_level is None:
            r.explanation.append(f"Job requires a {r.required_level} degree but none was found in the resume.")
        elif achieved >= required:
            r.explanation.append(f"{r.highest_level} degree meets the {r.required_level} requirement.")
        else:
            r.explanation.append(
                f"{r.highest_level} degree is below the required {r.required_level} "
                f"(level {achieved}/{required}).")

        field_score = self._field_score(r)
        share = p.education_level_share
        return round(share * level_score + (1 - share) * field_score, 4)

    def _field_score(self, r: EducationResult) -> float:
        """Score (0–1) for field-of-study alignment, with an explanation."""
        if not r.job_fields:
            r.explanation.append("Job does not restrict the field of study.")
            return 1.0
        overlap = sorted(set(r.job_fields) & set(r.resume_fields))
        if overlap:
            r.explanation.append(f"Field of study matches: {', '.join(overlap)}.")
            return 1.0
        stem_resume = [f for f in r.resume_fields if FIELDS_OF_STUDY[f][1]]
        if r.accepts_related_field and stem_resume:
            r.explanation.append(
                f"{', '.join(stem_resume)} accepted as a related field "
                f"({self.policy.related_field_credit:.0%} credit).")
            return self.policy.related_field_credit
        r.explanation.append(
            f"Job asks for {', '.join(r.job_fields)}; resume field "
            f"({', '.join(r.resume_fields) or 'not stated'}) does not match.")
        return 0.0


# --------------------------------------------------------------------------- #
# Experience
# --------------------------------------------------------------------------- #
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_WORD_NUMBERS = {w: str(i) for i, w in enumerate(
    ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
     "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen"])}
_WORD_NUMBER_RE = re.compile(r"\b(" + "|".join(_WORD_NUMBERS) + r")\b", _I)

_DATE = r"(?:(?P<{p}m>[a-z]{{3,9}})\.?\s+|(?P<{p}n>\d{{1,2}})\s*[/.-]\s*)?(?P<{p}y>(?:19|20)\d{{2}})"
_RANGE_RE = re.compile(
    _DATE.format(p="s") + r"\s*(?:-|–|—|to|until|till|through)\s*"
    r"(?:" + _DATE.format(p="e") + r"|(?P<present>present|current|now|today|ongoing|till date|date))",
    _I,
)
_RESUME_YEARS_RE = re.compile(
    r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?"
    r"(?:\w+\s+){0,3}?(?:experience|exp\b)", _I)
_JOB_RANGE_YEARS_RE = re.compile(r"(\d{1,2})\s*\+?\s*(?:-|to)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)", _I)
_JOB_YEARS_RE = re.compile(r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)", _I)


@dataclass
class ExperienceResult:
    """Experience evidence and the resulting 0–1 match score."""

    required_years: float | None = None
    resume_years: float = 0.0
    stated_years: float = 0.0
    timeline_years: float = 0.0
    date_ranges: list[str] = field(default_factory=list)
    score: float = 0.0
    explanation: list[str] = field(default_factory=list)


class ExperienceExtractor:
    """Estimate years of experience and compare them to the job requirement."""

    #: Upper bound used to discard nonsensical values (e.g. "100 years").
    max_years: float = 45.0

    def __init__(self, policy: ScoringPolicy | None = None, today: date | None = None) -> None:
        """Create the extractor.

        Args:
            policy: Scoring policy for unspecified requirements.
            today: Reference date for "Present" (injectable for testing).
        """
        self.policy = policy or ScoringPolicy()
        self.today = today or date.today()

    # ------------------------------------------------------------ job side
    def required_years(self, job_text: str) -> float | None:
        """Largest minimum-years requirement stated in experience sentences."""
        text = _WORD_NUMBER_RE.sub(lambda m: _WORD_NUMBERS[m.group(1).lower()], job_text)
        values: list[float] = []
        for sentence in re.split(r"[\n.;]", text):
            if not re.search(r"experience|exp\b|background|track record", sentence, _I):
                continue
            ranges = list(_JOB_RANGE_YEARS_RE.finditer(sentence))
            values += [float(m.group(1)) for m in ranges]
            remainder = _JOB_RANGE_YEARS_RE.sub(" ", sentence)
            values += [float(m.group(1)) for m in _JOB_YEARS_RE.finditer(remainder)]
        values = [v for v in values if 0 < v <= self.max_years]
        return max(values) if values else None

    # --------------------------------------------------------- resume side
    def _month_index(self, month: str | None, number: str | None, year: str) -> tuple[int, bool]:
        """Convert a parsed date into an absolute month index.

        Returns:
            ``(index, has_month)`` where ``has_month`` is False for year-only dates.
        """
        month_no = None
        if month:
            month_no = _MONTHS.get(month[:3].lower())
        elif number and 1 <= int(number) <= 12:
            month_no = int(number)
        return int(year) * 12 + (month_no or 1) - 1, month_no is not None

    def _timeline_months(self, text: str) -> tuple[int, list[str]]:
        """Total months covered by date ranges in ``text`` (overlaps merged)."""
        intervals: list[tuple[int, int]] = []
        labels: list[str] = []
        now = self.today.year * 12 + self.today.month - 1
        for match in _RANGE_RE.finditer(text):
            if match.group("sm") and match.group("sm")[:3].lower() not in _MONTHS:
                continue  # e.g. "Since 2019" – not a month name
            start, _ = self._month_index(match.group("sm"), match.group("sn"), match.group("sy"))
            if match.group("present"):
                end, inclusive = now, True
            else:
                if match.group("em") and match.group("em")[:3].lower() not in _MONTHS:
                    continue
                end, inclusive = self._month_index(match.group("em"), match.group("en"), match.group("ey"))
            end = min(end + (1 if inclusive else 0), now + 1)
            if end > start:
                intervals.append((start, end))
                labels.append(match.group(0).strip())

        total, cursor_end = 0, -1
        for start, end in sorted(intervals):
            start = max(start, cursor_end)
            if end > start:
                total += end - start
                cursor_end = end
        return total, labels

    def _experience_text(self, resume_text: str) -> str:
        """Text in which date ranges represent employment."""
        sections = split_sections(resume_text)
        if sections.get("experience"):
            return sections["experience"]
        excluded = {"education", "projects", "certifications", "achievements", "publications"}
        body = "\n".join(text for name, text in sections.items() if name not in excluded)
        return "\n".join(ln for ln in body.splitlines() if not _degrees_in(ln))

    def analyze(self, resume_text: str, job_text: str) -> ExperienceResult:
        """Extract experience from both documents and score the match."""
        stated = [float(m.group(1)) for m in _RESUME_YEARS_RE.finditer(resume_text)]
        stated = [v for v in stated if v <= self.max_years]
        months, ranges = self._timeline_months(self._experience_text(resume_text))
        result = ExperienceResult(
            required_years=self.required_years(job_text),
            stated_years=max(stated, default=0.0),
            timeline_years=round(months / 12, 1),
            date_ranges=ranges,
        )
        result.resume_years = max(result.stated_years, result.timeline_years)
        result.score = self._score(result)
        return result

    def _score(self, r: ExperienceResult) -> float:
        """Ratio of candidate years to required years, capped at 1."""
        source = []
        if r.timeline_years:
            source.append(f"{r.timeline_years:g} yrs from {len(r.date_ranges)} dated role(s)")
        if r.stated_years:
            source.append(f"{r.stated_years:g} yrs stated explicitly")
        evidence = "; ".join(source) or "no dated roles or stated years found"
        r.explanation.append(f"Resume experience: {r.resume_years:g} years ({evidence}).")

        if r.required_years is None:
            if r.resume_years > 0:
                r.explanation.append("Job states no minimum years; experience evidence found.")
                return self.policy.experience_unspecified_with_evidence
            r.explanation.append("Neither document quantifies experience; neutral credit applied.")
            return self.policy.experience_unspecified_no_evidence

        ratio = min(1.0, r.resume_years / r.required_years)
        verdict = "meets" if ratio >= 1 else "is below"
        r.explanation.append(
            f"{r.resume_years:g} years {verdict} the {r.required_years:g}+ years required "
            f"({ratio:.0%} credit).")
        return round(ratio, 4)
