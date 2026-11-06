"""Rule-based, explainable recommendation engine.

Every recommendation records the *trigger* (the observed evidence that fired the
rule) so users can see exactly why a suggestion was made.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import IntEnum

from src.config import DEGREE_LEVELS
from src.nlp.extractor import SkillAnalysis
from src.nlp.profile_extractor import EducationResult, ExperienceResult
from src.nlp.similarity import SimilarityResult
from src.nlp.vectorizer import VectorizationResult
from src.scoring.quality import ResumeQuality


class Priority(IntEnum):
    """Recommendation priority (lower value = more urgent)."""

    HIGH = 1
    MEDIUM = 2
    LOW = 3

    @property
    def label(self) -> str:
        """Title-case label for display."""
        return self.name.title()


@dataclass(frozen=True)
class Recommendation:
    """A single actionable suggestion.

    Attributes:
        title: Short imperative headline.
        detail: Concrete guidance.
        priority: Urgency.
        area: Area of the resume it concerns (Skills, Experience, ...).
        trigger: Evidence that fired the rule (explainability).
        skills: Skills referenced by the recommendation, if any.
    """

    title: str
    detail: str
    priority: Priority
    area: str
    trigger: str
    skills: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        """JSON-serialisable representation."""
        data = asdict(self)
        data["priority"] = self.priority.label
        data["skills"] = list(self.skills)
        return data


@dataclass(frozen=True)
class SkillTemplate:
    """Category-specific wording for missing-skill recommendations."""

    title: str
    detail: str


#: Category → template. ``{skills}`` is replaced with the missing skill names.
CATEGORY_TEMPLATES: dict[str, SkillTemplate] = {
    "Programming Languages": SkillTemplate(
        "Demonstrate {skills} in your work",
        "Add a project or role bullet written in {skills}. Link the GitHub repository and "
        "describe what the code does, its scale and its tests."),
    "AI/ML": SkillTemplate(
        "Add machine-learning work using {skills}",
        "Describe an ML project that uses {skills}: the dataset, the modelling approach and a "
        "measurable result (e.g. 'raised F1 from 0.71 to 0.84')."),
    "Data Science & Analytics": SkillTemplate(
        "Show analytics experience with {skills}",
        "Add a bullet where you used {skills} to answer a business question, and state the "
        "decision or metric it influenced."),
    "Big Data": SkillTemplate(
        "Highlight large-scale data processing with {skills}",
        "Mention pipelines built with {skills}, including data volume (GB/TB, rows/day) and "
        "latency or cost improvements."),
    "Databases": SkillTemplate(
        "Mention database experience with {skills}",
        "Describe schemas you designed or queries you optimised using {skills}, with "
        "performance gains where possible."),
    "Cloud": SkillTemplate(
        "Mention cloud deployment experience with {skills}",
        "State which services on {skills} you used, what you deployed, and the scale, uptime "
        "or cost results. Even a personal project deployed to the free tier counts."),
    "DevOps": SkillTemplate(
        "Add DevOps projects using {skills}",
        "Containerise or automate one of your projects with {skills} and describe the "
        "deployment pipeline (build → test → deploy) and its impact on release frequency."),
    "Web Frontend": SkillTemplate(
        "Showcase front-end work with {skills}",
        "Add a project built with {skills}, with a live demo link and a note on "
        "performance, accessibility or user metrics."),
    "Web Backend": SkillTemplate(
        "Showcase back-end/API work with {skills}",
        "Describe services or APIs you built with {skills}: endpoints, throughput and "
        "reliability figures."),
    "Mobile": SkillTemplate(
        "Add mobile development experience with {skills}",
        "Mention apps built with {skills}, including store links, downloads or ratings."),
    "Testing & QA": SkillTemplate(
        "Show your testing practice with {skills}",
        "State the tools ({skills}) and the coverage or defect-rate improvements you achieved."),
    "Security": SkillTemplate(
        "Highlight security experience with {skills}",
        "Mention where you applied {skills} (auth flows, audits, hardening) and the risk it "
        "reduced."),
    "Tools": SkillTemplate(
        "List the tools {skills}",
        "Add {skills} to your skills section and mention them in the context of a "
        "project or team workflow."),
    "Methodologies": SkillTemplate(
        "Mention working with {skills}",
        "Describe your role in {skills} ceremonies or processes (sprint length, team size, "
        "delivery cadence)."),
    "Computer Science Fundamentals": SkillTemplate(
        "Demonstrate strength in {skills}",
        "Reference coursework, competitive programming or design work that shows {skills}."),
    "Soft Skills": SkillTemplate(
        "Give evidence of {skills}",
        "Instead of listing {skills}, show them: e.g. 'Led a 4-person team', "
        "'Presented results to senior leadership'."),
}
_DEFAULT_TEMPLATE = SkillTemplate(
    "Add evidence of {skills}",
    "Mention {skills} explicitly in your skills section and in at least one project or "
    "experience bullet.")


@dataclass(frozen=True)
class RecommendationThresholds:
    """Thresholds that trigger the non-skill rules."""

    low_similarity: float = 0.35
    min_quantified_lines: int = 3
    min_action_verbs: int = 5
    min_words: int = 300
    max_words: int = 1000
    max_skills_per_recommendation: int = 4
    keyword_suggestions: int = 8


@dataclass
class RecommendationReport:
    """All recommendations plus detected strengths."""

    recommendations: list[Recommendation] = field(default_factory=list)
    strengths: list[str] = field(default_factory=list)

    def by_priority(self, priority: Priority) -> list[Recommendation]:
        """Recommendations with the given priority."""
        return [r for r in self.recommendations if r.priority == priority]

    def to_dict(self) -> dict:
        """JSON-serialisable representation."""
        return {"recommendations": [r.to_dict() for r in self.recommendations],
                "strengths": list(self.strengths)}


class RecommendationEngine:
    """Generate prioritised, explainable resume improvements."""

    def __init__(self, thresholds: RecommendationThresholds | None = None) -> None:
        """Create the engine with optional custom thresholds."""
        self.t = thresholds or RecommendationThresholds()

    def generate(
        self,
        skills: SkillAnalysis,
        similarity: SimilarityResult,
        education: EducationResult,
        experience: ExperienceResult,
        quality: ResumeQuality,
        vectors: VectorizationResult | None = None,
    ) -> RecommendationReport:
        """Run every rule and return a sorted report."""
        report = RecommendationReport()
        recs = report.recommendations
        recs += self._skill_rules(skills)
        recs += self._keyword_rules(similarity, vectors)
        recs += self._education_rules(education)
        recs += self._experience_rules(experience)
        recs += self._impact_rules(quality)
        recs += self._structure_rules(quality)
        recs.sort(key=lambda r: (r.priority, r.area))
        report.strengths = self._strengths(skills, similarity, education, experience, quality)
        return report

    # ------------------------------------------------------------- rules
    def _skill_rules(self, skills: SkillAnalysis) -> list[Recommendation]:
        """One recommendation per category of missing skills."""
        recs: list[Recommendation] = []
        for category, names in skills.by_category(skills.missing).items():
            required = [n for n in names if skills.job_skills[n].required]
            shown = (required or names)[: self.t.max_skills_per_recommendation]
            template = CATEGORY_TEMPLATES.get(category, _DEFAULT_TEMPLATE)
            skill_list = ", ".join(shown)
            preferred = [n for n in names if n not in required]
            evidence = "; ".join(part for part in (
                f"required: {', '.join(required)}" if required else "",
                f"preferred: {', '.join(preferred)}" if preferred else "",
            ) if part)
            recs.append(Recommendation(
                title=template.title.format(skills=skill_list),
                detail=template.detail.format(skills=skill_list)
                + " If you already have this experience, name it explicitly: ATS systems match exact terms.",
                priority=Priority.HIGH if required else Priority.MEDIUM,
                area="Skills",
                trigger=f"Missing {category} skill(s) from the job ({evidence}).",
                skills=tuple(names),
            ))
        return recs

    def _keyword_rules(self, similarity: SimilarityResult,
                       vectors: VectorizationResult | None) -> list[Recommendation]:
        """Suggest mirroring high-weight job terms when similarity is low."""
        if vectors is None or similarity.score >= self.t.low_similarity:
            return []
        terms = [t for t, _ in vectors.missing_job_terms(self.t.keyword_suggestions * 3) if " " not in t]
        terms = terms[: self.t.keyword_suggestions]
        if not terms:
            return []
        return [Recommendation(
            title="Mirror the job description's terminology",
            detail="Weave these high-weight job keywords into your summary and bullets where they "
                   f"truthfully apply: {', '.join(terms)}.",
            priority=Priority.HIGH if similarity.score < self.t.low_similarity / 2 else Priority.MEDIUM,
            area="Keywords",
            trigger=f"Document similarity is {similarity.percentage:.1f}% "
                    f"(below the {self.t.low_similarity:.0%} threshold).",
        )]

    @staticmethod
    def _education_rules(education: EducationResult) -> list[Recommendation]:
        """Flag degree-level or field mismatches."""
        if education.required_level is None or education.score >= 1.0:
            return []
        if education.highest_level is None:
            return [Recommendation(
                title="Add a clear Education section",
                detail=f"The job requires a {education.required_level} degree. List your degree, "
                       "major, institution and graduation year under an 'Education' heading.",
                priority=Priority.HIGH, area="Education",
                trigger=(f"Only an in-progress {', '.join(education.pursuing_degrees)} degree was "
                         "detected (not yet completed)." if education.pursuing_degrees
                         else "No degree was detected in the resume."))]
        if DEGREE_LEVELS[education.highest_level] < DEGREE_LEVELS[education.required_level]:
            return [Recommendation(
                title="Offset the degree-level gap",
                detail=f"The job asks for a {education.required_level} degree. Highlight equivalent "
                       "experience, certifications or advanced coursework to compensate.",
                priority=Priority.MEDIUM, area="Education",
                trigger=f"Highest degree detected: {education.highest_level}.")]
        return [Recommendation(
            title="Clarify your field of study",
            detail=f"The job prefers {', '.join(education.job_fields)}. State your major explicitly "
                   "and list relevant coursework (e.g. algorithms, statistics, ML).",
            priority=Priority.LOW, area="Education",
            trigger=f"Resume field(s): {', '.join(education.resume_fields) or 'not detected'}.")]

    @staticmethod
    def _experience_rules(experience: ExperienceResult) -> list[Recommendation]:
        """Flag missing dates or insufficient years of experience."""
        recs: list[Recommendation] = []
        if not experience.date_ranges:
            recs.append(Recommendation(
                title="Add dates to every role",
                detail="Use a consistent 'Mon YYYY - Mon YYYY' (or 'Present') format so ATS systems "
                       "can calculate your total experience.",
                priority=Priority.MEDIUM, area="Experience",
                trigger="No employment date ranges were detected."))
        if experience.required_years and experience.resume_years < experience.required_years:
            gap = experience.required_years - experience.resume_years
            recs.append(Recommendation(
                title="Surface all relevant experience",
                detail="Include internships, freelance, research and significant open-source work "
                       "with dates. Emphasise the scope and ownership of each role.",
                priority=Priority.HIGH if gap >= 2 else Priority.MEDIUM, area="Experience",
                trigger=f"Detected {experience.resume_years:g} years vs. "
                        f"{experience.required_years:g}+ required."))
        return recs

    def _impact_rules(self, quality: ResumeQuality) -> list[Recommendation]:
        """Encourage quantified outcomes and strong action verbs."""
        recs: list[Recommendation] = []
        if quality.quantified_lines < self.t.min_quantified_lines:
            recs.append(Recommendation(
                title="Include quantified project outcomes",
                detail="Rewrite bullets in the 'Action + Task + Result' form with numbers, e.g. "
                       "'Reduced inference latency by 40% by quantising the model'.",
                priority=Priority.HIGH, area="Impact",
                trigger=f"Only {quality.quantified_lines} line(s) contain metrics "
                        f"(target: {self.t.min_quantified_lines}+)."))
        if len(quality.action_verbs_used) < self.t.min_action_verbs:
            recs.append(Recommendation(
                title="Start bullets with strong action verbs",
                detail="Open bullets with verbs such as Built, Deployed, Optimised, Led, Automated "
                       "or Reduced instead of 'Responsible for'.",
                priority=Priority.MEDIUM, area="Impact",
                trigger=f"{len(quality.action_verbs_used)} distinct action verb(s) found "
                        f"(target: {self.t.min_action_verbs}+)."))
        return recs

    def _structure_rules(self, quality: ResumeQuality) -> list[Recommendation]:
        """Check sections, contact details and length."""
        recs: list[Recommendation] = []
        if quality.missing_sections:
            names = ", ".join(s.title() for s in quality.missing_sections)
            recs.append(Recommendation(
                title="Use standard section headings",
                detail=f"Add clearly-labelled sections for: {names}. ATS parsers rely on standard "
                       "headings to map your content.",
                priority=Priority.MEDIUM if "experience" in quality.missing_sections
                or "skills" in quality.missing_sections else Priority.LOW,
                area="Formatting",
                trigger=f"Section headings not detected: {names}."))
        missing_contact = [label for label, present in (
            ("email", quality.has_email), ("phone number", quality.has_phone),
            ("LinkedIn URL", quality.has_linkedin), ("GitHub/portfolio link", quality.has_github),
        ) if not present]
        if missing_contact:
            recs.append(Recommendation(
                title="Complete your contact details",
                detail=f"Add your {', '.join(missing_contact)} to the header.",
                priority=Priority.MEDIUM if "email" in missing_contact else Priority.LOW,
                area="Contact",
                trigger=f"Not found: {', '.join(missing_contact)}."))
        if quality.word_count < self.t.min_words:
            recs.append(Recommendation(
                title="Expand your resume",
                detail="Add detail to projects and roles: technologies used, your contribution "
                       "and measurable results.",
                priority=Priority.MEDIUM, area="Formatting",
                trigger=f"Resume has {quality.word_count} words (recommended {self.t.min_words}"
                        f"-{self.t.max_words})."))
        elif quality.word_count > self.t.max_words:
            recs.append(Recommendation(
                title="Condense your resume",
                detail="Keep it to 1-2 pages: remove outdated roles and merge similar bullets.",
                priority=Priority.LOW, area="Formatting",
                trigger=f"Resume has {quality.word_count} words (recommended at most "
                        f"{self.t.max_words})."))
        return recs

    def _strengths(self, skills: SkillAnalysis, similarity: SimilarityResult,
                   education: EducationResult, experience: ExperienceResult,
                   quality: ResumeQuality) -> list[str]:
        """Positive findings worth keeping."""
        strengths: list[str] = []
        if skills.matched:
            strengths.append(f"Matches {len(skills.matched)} job skill(s): {', '.join(skills.matched[:8])}.")
        if similarity.score >= self.t.low_similarity:
            strengths.append(f"Strong keyword alignment with the job ({similarity.percentage:.1f}% similarity).")
        if education.required_level and education.score >= 1.0:
            strengths.append("Education fully meets the stated requirement.")
        if experience.required_years and experience.resume_years >= experience.required_years:
            strengths.append(f"Experience ({experience.resume_years:g} yrs) meets the requirement.")
        if quality.quantified_lines >= self.t.min_quantified_lines:
            strengths.append(f"{quality.quantified_lines} bullet(s) contain quantified results.")
        if skills.additional:
            strengths.append(f"Brings additional skills: {', '.join(skills.additional[:6])}.")
        return strengths
