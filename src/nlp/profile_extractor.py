"""Rule-based extraction of education level/field and years of experience."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from src.config import DEGREE_LEVELS, ScoringPolicy
from src.nlp.job_context import classify_units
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
        # "MS/PhD": an abbreviation followed by a slash and another degree.
        re.compile(r"\b(MS|M\.S)(?=\.?\s*/\s*(Ph|D))"),
        re.compile(r"\bpost[\s-]?graduate degree\b", _I),
    ),
    "Bachelor": (
        re.compile(r"\bbachelor'?s?\b|\bundergraduate degree\b", _I),
        re.compile(r"\b(B\.S\.|B\.Sc\.?|BSc|B\.Tech|BTech|B\.E\.|B\.Eng|BEng|BCA|BBA|B\.A\.|B\.Com)(?![a-z])"),
        re.compile(r"\b(BS|BA|BE)\s+(in|of)\b"),
        # "BS/MS", "BA/BS": an abbreviation followed by a slash and another degree.
        re.compile(r"\b(BS|BA|BE|BSc)(?=\s*/\s*[BM])"),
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
#: Explicit statements that no degree is needed.
_NO_DEGREE = re.compile(
    r"\b(no|without\s+an?|without)\s+(\w+\s+){0,2}degrees?\b"
    r"|\bdegrees?\s+(is\s+|are\s+)?(not\s+(required|necessary|needed|mandatory|essential)|optional)\b"
    r"|\bdegrees?\s+(\w+\s+){0,3}(is|are)\s+not\s+(required|necessary|needed|mandatory)\b",
    _I)
#: Explicit phrases showing a qualification is still being studied. Weak words
#: such as "current" or "present" are deliberately absent: they only count as
#: part of a date range ("2023 - Present"), see ``_degree_in_progress``.
_PURSUING = re.compile(
    r"\b(pursuing|expected|anticipated|in progress|currently (enrolled|pursuing|studying|attending)|"
    r"enrolled in|candidate|to be completed)\b", _I)
_YEAR = re.compile(r"\b(19|20)\d{2}\b")
#: A line that continues a degree entry (institution name).
_INSTITUTION = re.compile(r"\b(university|college|institute|school|academy|polytechnic|iit|nit)\b", _I)
#: A line made only of dates, separators and status words ("2017 - 2021", "Expected 2027").
_DATES_ONLY = re.compile(
    r"^[\s(),|:\-–—]*((19|20)\d{2}|present|current|ongoing|now|expected|anticipated|to|"
    r"jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*|"
    r"spring|summer|fall|autumn|winter|[\s(),|:\-–—.])+$", _I)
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
    #: Degrees the candidate is still studying for (not counted as completed).
    pursuing_degrees: list[str] = field(default_factory=list)
    #: Degrees the job lists as preferred / a plus (not required).
    preferred_degrees: list[str] = field(default_factory=list)
    #: True when the job explicitly says no degree is required.
    no_degree_required: bool = False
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

    def __init__(self, policy: ScoringPolicy | None = None, today: date | None = None) -> None:
        """Create the extractor.

        Args:
            policy: Scoring policy.
            today: Reference date for deciding whether a degree is still in
                progress (injectable for testing).
        """
        self.policy = policy or ScoringPolicy()
        self.today = today or date.today()

    def _degree_in_progress(self, text: str) -> bool | None:
        """Status evidence in ``text``: True (in progress), False (completed) or None.

        In order: an explicit marker ("pursuing", "expected", "currently
        enrolled", ...) or a date range ending in "Present"/"Current" means in
        progress; otherwise any year decides (a year after today means in
        progress). Text with no marker and no year gives no evidence.
        """
        if _PURSUING.search(text):
            return True
        if any(m.group("present") for m in _RANGE_RE.finditer(text)):
            return True
        years = [int(m.group(0)) for m in _YEAR.finditer(text)]
        if years:
            return max(years) > self.today.year
        return None

    def _split_completed_pursuing(self, lines: list[str]) -> tuple[list[str], list[str]]:
        """Classify each degree as completed or in progress.

        A degree's status comes from its own line first. Only when that line
        has no status evidence is the next line consulted, and only if it is a
        continuation of the entry (an institution line or a dates-only line)
        that holds no other degree. Unrelated lines ("Current GPA: 8.6",
        "Teaching Assistant (2023 - Present)") never change the status. A
        degree with no evidence at all is treated as completed.
        """
        completed: set[str] = set()
        pursuing: set[str] = set()
        for index, line in enumerate(lines):
            degrees = _degrees_in(line)
            if not degrees:
                continue
            status = self._degree_in_progress(line)
            if status is None and index + 1 < len(lines):
                following = lines[index + 1]
                continues = _INSTITUTION.search(following) or _DATES_ONLY.match(following)
                if continues and not _degrees_in(following):
                    status = self._degree_in_progress(following)
            (pursuing if status else completed).update(degrees)

        def order(levels: set[str]) -> list[str]:
            return sorted(levels, key=lambda lvl: DEGREE_LEVELS[lvl], reverse=True)

        return order(completed), order(pursuing)

    def _job_requirements(self, job_text: str) -> tuple[set[str], set[str], bool]:
        """Return (required degrees, preferred degrees, explicit no-degree flag)."""
        units = classify_units(job_text, lambda lo, hi: bool(_degrees_in(job_text[lo:hi])))
        required: set[str] = set()
        preferred: set[str] = set()
        no_degree = False
        for unit in units:
            if _NO_DEGREE.search(unit.text):
                no_degree = True
                continue
            degrees = set(_degrees_in(unit.text))
            if not degrees and _GENERIC_DEGREE.search(unit.text):
                degrees = {"Bachelor"}  # a bare "degree" is read as a bachelor's degree
            (preferred if unit.preferred else required).update(degrees)
        return required, preferred, no_degree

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
        completed, pursuing = self._split_completed_pursuing(lines)
        required, preferred, no_degree = self._job_requirements(job_text)
        result = EducationResult(
            resume_degrees=completed,
            resume_fields=_fields_in(edu_text),
            job_degrees=_degrees_in(job_text),
            pursuing_degrees=pursuing,
            no_degree_required=no_degree and not required,
            accepts_related_field=bool(_RELATED_FIELD.search(job_text)),
            evidence=[ln.strip() for ln in lines if _degrees_in(ln)][:5] or lines[:3],
        )
        result.highest_level = completed[0] if completed else None
        result.preferred_degrees = sorted(preferred - required, key=lambda lvl: DEGREE_LEVELS[lvl],
                                          reverse=True)

        if required:
            # "Bachelor's or Master's" / "BS/MS" → the minimum acceptable level is required.
            result.required_level = min(required, key=lambda lvl: DEGREE_LEVELS[lvl])
            if not set(_degrees_in(job_text)) & required:
                result.explanation.append("Job mentions a 'degree' without a level; treated as Bachelor.")
        if result.no_degree_required:
            result.explanation.append("Job explicitly states that no degree is required.")
        if result.preferred_degrees:
            result.explanation.append(
                f"Preferred (not required): {', '.join(result.preferred_degrees)} degree.")
        if pursuing:
            result.explanation.append(
                f"{', '.join(pursuing)} degree in progress: not counted as completed.")

        # Only look for fields in sentences that talk about degrees.
        degree_sentences = [s for s in re.split(r"(?<=[.;\n])", job_text)
                            if (_degrees_in(s) or _GENERIC_DEGREE.search(s)) and not _NO_DEGREE.search(s)]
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
#: Season → (first month, last month). Winter spans the year boundary.
_SEASONS = {"spring": (3, 5), "summer": (6, 8), "fall": (9, 11), "autumn": (9, 11), "winter": (12, 14)}
_WORD_NUMBERS = {w: str(i) for i, w in enumerate(
    ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
     "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen"])}
_WORD_NUMBER_RE = re.compile(r"\b(" + "|".join(_WORD_NUMBERS) + r")\b", _I)

_MONTH_RE = (r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
             r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?")
_SEASON_RE = r"spring|summer|fall|autumn|winter"
#: A date, either year-first numeric ("2019-03", "2019/03"; tried first) or an
#: optional month name / season / numeric month followed by a 4-digit or 'yy year.
#: Year-first months are captured as any 1–2 digits so impossible months
#: ("2019/13") can be rejected instead of being re-read as something else.
_DATE = (r"(?:(?P<{p}iy>(?<!\d)(?:19|20)\d{{2}})[/-](?P<{p}im>\d{{1,2}})(?![\d/.-])"
         r"|(?:(?:\b(?P<{p}m>" + _MONTH_RE + r")\.?|\b(?P<{p}s>" + _SEASON_RE + r"))\s*"
         r"|(?P<{p}n>\d{{1,2}})\s*[/.-]\s*)?"
         r"(?P<{p}y>(?<!\d)(?:19|20)\d{{2}}(?!\d)|['’]\d{{2}}(?!\d)))")
_PRESENT = r"(?P<present>present|current|now|today|ongoing|till date|to date)\b"
_RANGE_RE = re.compile(
    _DATE.format(p="s") + r"\s*(?:-|–|—|to|until|till|through|thru)\s*"
    r"(?:" + _DATE.format(p="e") + r"|" + _PRESENT + r")", _I)
#: "2022-23" (academic/fiscal-year style). Dash separators only: "2021/22" is
#: year-month notation. The two-digit end is further validated in
#: ``_timeline_months`` (it must be ≥ 13, so it cannot be a month, and later
#: than the start year).
_SHORT_RANGE_RE = re.compile(r"(?<!\d)(?P<sy>(?:19|20)\d{2})\s*[-–]\s*(?P<ey2>\d{2})(?![\d/.-])")
#: "Since 2020", "Since Mar 2021".
_SINCE_RE = re.compile(r"\bsince\s+" + _DATE.format(p="s"), _I)
#: A standalone season, e.g. "Summer 2022" (a short internship).
_SEASON_ONLY_RE = re.compile(r"\b(?P<ss>" + _SEASON_RE + r")\s+(?P<sy>(?:19|20)\d{2}|['’]\d{2})(?!\d)", _I)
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
    #: Exact number of documented months (timeline_years is rounded for display).
    timeline_months: int = 0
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
    # Date policy (documented in README, tested in test_phase3_regressions):
    #   * Every endpoint becomes a calendar month; durations count BOTH endpoint
    #     months ("Jan 2019 - Jan 2021" = 25 months).
    #   * A year-only endpoint has an unknown month, so it is mapped to the
    #     middle of the year: start → July, end → June ("2019 - 2021" = 24).
    #   * Seasons: start → first month, end → last month (Summer = Jun–Aug).
    #   * "Present" = the current month. End dates after today are capped.
    #   * Ranges starting in the future are ignored; single years ("2021") or
    #     seasons without a year produce no experience.
    def _year(self, token: str) -> int:
        """Resolve a 4-digit or 'yy year (two-digit years never land in the future)."""
        if token[0] in "'’":
            yy = int(token[1:])
            return 2000 + yy if 2000 + yy <= self.today.year else 1900 + yy
        return int(token)

    def _endpoint(self, match: re.Match[str], prefix: str, is_end: bool) -> int | None:
        """Convert one parsed date endpoint into an absolute month index.

        Returns ``None`` for an impossible month (e.g. ``2019/13``, ``13/2020``)
        so the caller can reject the whole range instead of guessing.
        """
        def group(name: str) -> str | None:
            key = f"{prefix}{name}"
            return match.group(key) if key in match.re.groupindex else None

        if group("iy"):  # year-first numeric: 2019-03 / 2019/03
            month = int(group("im") or 0)
            return int(group("iy") or 0) * 12 + month - 1 if 1 <= month <= 12 else None
        year = self._year(group("y") or "")
        month_name, season, number = group("m"), group("s"), group("n")
        if month_name:
            month = _MONTHS[month_name[:3].lower()]
        elif season:
            first, last = _SEASONS[season.lower()]
            month = last if is_end else first
        elif number is not None:
            if not 1 <= int(number) <= 12:
                return None
            month = int(number)
        else:
            month = 6 if is_end else 7  # year only → mid-year
        return year * 12 + month - 1

    def _timeline_months(self, text: str, open_forms: bool = True) -> tuple[int, list[str]]:
        """Total months covered by dated roles in ``text`` (overlaps merged).

        Args:
            text: Text whose date ranges represent employment.
            open_forms: Also count "Since 2020" and standalone seasons
                ("Summer 2022"). These forms are only reliable inside a
                recognised Experience section, where they cannot be a summary
                remark ("coding since 2010") or an academic honour
                ("Dean's list, Fall 2019").
        """
        now = self.today.year * 12 + self.today.month - 1
        raw: list[tuple[int, int, bool, str, tuple[int, int]]] = []
        for match in _RANGE_RE.finditer(text):
            start = self._endpoint(match, "s", is_end=False)
            end = now if match.group("present") else self._endpoint(match, "e", is_end=True)
            if start is None or end is None:
                continue  # impossible month: reject rather than guess
            year_only = not any(match.group(g) for g in
                                ("sm", "ss", "sn", "siy", "em", "es", "en", "eiy"))
            raw.append((start, end, year_only, match.group(0).strip(), match.span()))
        for match in _SHORT_RANGE_RE.finditer(text):
            start_year, end_two = int(match.group("sy")), int(match.group("ey2"))
            # "2021-05" is a year-month date and "2010-11" may be one too, so the
            # two-digit end must be impossible as a month (≥ 13) and later than
            # the start year's last two digits.
            if end_two < 13 or end_two <= start_year % 100:
                continue
            end_year = start_year // 100 * 100 + end_two
            raw.append((start_year * 12 + 6, end_year * 12 + 5, True, match.group(0), match.span()))
        if not open_forms:
            return self._merge(raw, now)
        for match in _SINCE_RE.finditer(text):
            start = self._endpoint(match, "s", is_end=False)
            if start is not None:
                raw.append((start, now, False, match.group(0).strip(), match.span()))
        for match in _SEASON_ONLY_RE.finditer(text):
            first, last = _SEASONS[match.group("ss").lower()]
            year = self._year(match.group("sy"))
            raw.append((year * 12 + first - 1, year * 12 + last - 1, False, match.group(0), match.span()))
        return self._merge(raw, now)

    @staticmethod
    def _merge(raw: list[tuple[int, int, bool, str, tuple[int, int]]], now: int) -> tuple[int, list[str]]:
        """Validate candidate intervals and merge overlaps into a month total."""
        intervals: list[tuple[int, int]] = []
        labels: list[str] = []
        taken: list[tuple[int, int]] = []
        for start, end, year_only, label, span in raw:
            if any(s < span[1] and span[0] < e for s, e in taken):
                continue  # e.g. "Summer 2022" already inside "Summer 2021 - Summer 2022"
            if start > now:
                continue  # future roles are ignored
            end = min(end, now)
            if end < start:
                if not year_only:
                    continue
                end = start  # "2021 - 2021": count one month rather than inventing more
            taken.append(span)
            intervals.append((start, end + 1))  # half-open
            labels.append(label)

        total, cursor_end = 0, -1
        for start, end in sorted(intervals):
            start = max(start, cursor_end)
            if end > start:
                total += end - start
                cursor_end = end
        return total, labels

    def _experience_text(self, resume_text: str) -> str:
        """Text in which date ranges represent employment."""
        return self._experience_scope(resume_text)[0]

    def _experience_scope(self, resume_text: str) -> tuple[str, bool]:
        """Return (employment text, whether it is a recognised Experience section)."""
        sections = split_sections(resume_text)
        if sections.get("experience"):
            return sections["experience"], True
        return self._fallback_experience_text(sections), False

    @staticmethod
    def _fallback_experience_text(sections: dict[str, str]) -> str:
        """Whole document minus education/project-like sections and degree lines."""
        excluded = {"education", "projects", "certifications", "achievements", "publications"}
        body = "\n".join(text for name, text in sections.items() if name not in excluded)
        return "\n".join(ln for ln in body.splitlines() if not _degrees_in(ln))

    def analyze(self, resume_text: str, job_text: str) -> ExperienceResult:
        """Extract experience from both documents and score the match."""
        stated = [float(m.group(1)) for m in _RESUME_YEARS_RE.finditer(resume_text)]
        stated = [v for v in stated if v <= self.max_years]
        scope_text, in_section = self._experience_scope(resume_text)
        months, ranges = self._timeline_months(scope_text, open_forms=in_section)
        result = ExperienceResult(
            required_years=self.required_years(job_text),
            stated_years=max(stated, default=0.0),
            timeline_years=round(months / 12, 1),
            timeline_months=months,
            date_ranges=ranges,
        )
        # The dated timeline is authoritative; a stated figure is used only when
        # no role carries dates (and is then labelled as unverified).
        result.resume_years = result.timeline_years if ranges else result.stated_years
        result.score = self._score(result)
        return result

    #: Difference (years) between stated and documented experience worth reporting.
    discrepancy_note_years: float = 1.0

    def _score(self, r: ExperienceResult) -> float:
        """Ratio of candidate years to required years, capped at 1."""
        if r.date_ranges:
            r.explanation.append(
                f"Resume experience: {r.resume_years:g} years documented by "
                f"{len(r.date_ranges)} dated role(s).")
            if r.stated_years and abs(r.stated_years - r.timeline_years) >= self.discrepancy_note_years:
                r.explanation.append(
                    f"Discrepancy: the resume states {r.stated_years:g} years, but dated roles "
                    f"document {r.timeline_years:g}; the documented timeline is used.")
        elif r.stated_years:
            r.explanation.append(
                f"Resume experience: {r.resume_years:g} years as stated in the text "
                "(unverified: no dated roles found).")
        else:
            r.explanation.append("Resume experience: 0 years (no dated roles or stated years found).")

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
