"""Context rules for skill names that are also ordinary English words.

Skills such as *Go*, *Swift*, *React*, *Flask* or *C* are flagged in the
``ambiguous_terms`` column of ``skills_database.csv``. A match on an ambiguous
term is accepted only when:

1. no **negative rule** fires (e.g. "Go to market", "react to", "social
   networking", "Grade: C"), **and**
2. it appears in a **technical context**:

   * inside a *Skills* section of the document,
   * on a line that contains only that term (e.g. a bullet ``- Go``),
   * in a delimited **list** such as ``Languages: Go, Rust, C++``,
   * in the same sentence as another *unambiguous* skill, or
   * in the same sentence as a technical **cue** word ("programming",
     "APIs", "deployed", "experience with", ...).

The rules are deliberately explainable: each decision can be traced to one of
the conditions above.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.nlp.sections import detect_heading

_I = re.IGNORECASE

#: Skill name → (pattern on text *before* the match, pattern on text *after*).
#: "before" patterns are matched against the preceding ~40 characters and must
#: end at the match (they are anchored with ``$``); "after" patterns are
#: anchored at the start of the following text.
NEGATIVE_RULES: dict[str, tuple[re.Pattern[str] | None, re.Pattern[str] | None]] = {
    "React": (None, re.compile(r"^\s+(to|quickly|swiftly|accordingly|positively|calmly)\b", _I)),
    "Flask": (re.compile(r"\b(glass|lab|laboratory|hip|thermos|vacuum|conical|erlenmeyer)\s+$", _I),
              re.compile(r"^\s+of\b", _I)),
    # A capitalised word after "Ruby" is almost always a surname ("Ruby Patel").
    "Ruby": (None, re.compile(r"^\s+(?!On\b|Gems\b)[A-Z][a-z]+\b")),
    "Swift": (None, re.compile(
        r"^\s+(delivery|resolution|response|turnaround|action|execution|decision|progress|"
        r"recovery|feedback|completion)\b", _I)),
    "Go": (None, re.compile(r"^(\s+to[\s-]+market|-|\s+live\b|\s+ahead\b|\s+above\b|\s+beyond\b)", _I)),
    "Docker": (re.compile(r"\b(shipping|cargo|storage|plastic|food|freight|intermodal)\s+$", _I), None),
    "Computer Networks": (
        re.compile(r"\b(social|professional|business|career|industry|alumni|personal)\s+$", _I),
        re.compile(r"^\s+(events?|opportunities|sessions?|mixers?|lunch(es)?)\b", _I)),
    "C": (re.compile(r"(\b(grades?|class|section|type|level|vitamin|plan|tier|category|building|"
                     r"block|room|part|appendix|annex|unit)\W*|\b(earned|got|scored|received|"
                     r"achieved)\s+an?\s+)$", _I), None),
    "R": (re.compile(r"\b(grades?|section|type|class)\W*$", _I), None),
    "Apache Spark": (None, re.compile(
        r"^\s+(a|an|the|of|curiosity|interest|innovation|change|conversation|discussion|growth|"
        r"ideas|debate|joy|creativity|engagement|adoption|excitement|enthusiasm)\b", _I)),
    "Hive": (re.compile(r"\ba\s+$", _I), re.compile(r"^\s+of\b", _I)),
    "Rust": (None, re.compile(r"^[\s-]+(proof|removal|resistant|resistance|stains?|belt|colou?red)\b", _I)),
    "Dart": (None, re.compile(r"^\s+(board|boards|tournament|game|games|team|league|throw)\b", _I)),
    "Excel": (None, re.compile(r"^\s+(at|in|as)\b", _I)),
    "Monitoring": (None, re.compile(
        r"^\s+(patients?|vitals|students?|progress|compliance|weather|wildlife|children)\b", _I)),
}
#: Single-letter skills that can also be a person's middle initial ("John R. Smith").
_INITIAL_SKILLS = frozenset({"C", "R"})
_NAME_BEFORE = re.compile(r"\b[A-Z][a-z]+\s+$")
_INITIAL_AFTER = re.compile(r"^\.(\s|$)")

#: Words and phrases that make a sentence technical.
TECH_CUES = re.compile(
    r"\b(programming|programmer|languages?|frameworks?|library|libraries|developers?|"
    r"development|developed|develop|engineers?|engineering|code|coding|codebase|apis?|apps?|"
    r"applications?|backend|back-end|frontend|front-end|full[\s-]stack|stack|web|scripts?|"
    r"scripting|sdks?|software|servers?|serverless|services?|microservices?|clusters?|"
    r"pipelines?|deploy|deployed|deploying|deployment|compiler|runtime|repository|repo|"
    r"open[\s-]source|kernel|embedded|firmware|mobile|ui|ux|query|queried|queries|querying|"
    r"dataframes?|etl|batch|streaming|statistical|spreadsheets?|pivot|vlookup|macros?|"
    r"formulas?|workbooks?|financial\s+models?|alerting|observability|metrics|uptime|"
    r"protocols?|routing|dns|lan|wan|firewalls?|orchestration|systems\s+programming|"
    r"algorithms?|big\s+data|hdfs)\b"
    r"|\b(experience|proficien\w*|expertise|knowledge|familiar\w*|skilled|fluent|fluency|"
    r"hands-on)\s+(with|in|of|using)\b",
    _I,
)

_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?;])\s+")
_LIST_SPLIT = re.compile(r"\s*[,|;/•·]\s*")
_BULLET = re.compile(r"^[\s\-*•▪◦·>]+")
_WINDOW = 120  # max characters on each side considered part of the sentence


@dataclass(frozen=True)
class Line:
    """A line of the document with its absolute offsets and section."""

    start: int
    end: int
    text: str
    section: str


class DocumentContext:
    """Pre-computed line/section structure used to judge ambiguous matches."""

    def __init__(self, text: str) -> None:
        """Index ``text`` into lines tagged with the section they belong to."""
        self.text = text
        self.lines: list[Line] = []
        section, offset = "header", 0
        for raw in text.split("\n"):
            heading = detect_heading(raw)
            if heading:
                section = heading
            self.lines.append(Line(offset, offset + len(raw), raw, section))
            offset += len(raw) + 1

    def line_at(self, position: int) -> Line:
        """Return the line containing ``position``."""
        for line in self.lines:
            if line.start <= position <= line.end:
                return line
        return self.lines[-1]

    def sentence_bounds(self, start: int, end: int) -> tuple[int, int]:
        """Absolute bounds of the sentence (within one line) around a match."""
        line = self.line_at(start)
        rel_start, rel_end = start - line.start, end - line.start
        lo, hi = 0, len(line.text)
        for boundary in _SENTENCE_BOUNDARY.finditer(line.text):
            if boundary.end() <= rel_start:
                lo = boundary.end()
            elif boundary.start() >= rel_end:
                hi = boundary.start()
                break
        lo, hi = max(lo, rel_start - _WINDOW), min(hi, rel_end + _WINDOW)
        return line.start + lo, line.start + hi


def _is_list_line(line: str) -> bool:
    """True for delimited lists such as ``Languages: Go, Rust, C++``."""
    body = _BULLET.sub("", line)
    if ":" in body:
        label, _, rest = body.partition(":")
        if len(label.split()) <= 4:
            body = rest
    items = [item for item in _LIST_SPLIT.split(body.strip()) if item]
    if len(items) < 3 and not (len(items) == 2 and "," in body):
        return False
    return all(len(item.split()) <= 4 for item in items)


def negative_rule_fires(skill: str, text: str, start: int, end: int) -> bool:
    """Return True if a negative rule rejects the match ``text[start:end]``."""
    before_rule, after_rule = NEGATIVE_RULES.get(skill, (None, None))
    before, after = text[max(0, start - 40):start], text[end:end + 40]
    if skill in _INITIAL_SKILLS and _NAME_BEFORE.search(before) and _INITIAL_AFTER.match(after):
        return True  # a middle initial, e.g. "John R. Smith"
    if before_rule and before_rule.search(before):
        return True
    return bool(after_rule and after_rule.search(after))


def has_technical_context(context: DocumentContext, start: int, end: int,
                          anchors: list[tuple[int, int]]) -> bool:
    """Decide whether an ambiguous match sits in a technical context.

    Args:
        context: Pre-computed document structure.
        start: Match start offset.
        end: Match end offset.
        anchors: Spans of *unambiguous* skill matches in the same document.
    """
    line = context.line_at(start)
    if line.section == "skills":
        return True
    bare = _BULLET.sub("", line.text).strip(" .:;,")
    if bare.lower() == context.text[start:end].lower():
        return True
    if _is_list_line(line.text):
        return True
    lo, hi = context.sentence_bounds(start, end)
    if any(lo <= a_start and a_end <= hi for a_start, a_end in anchors):
        return True
    return bool(TECH_CUES.search(context.text[lo:hi]))
