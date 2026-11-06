"""Explainable, weighted ATS scoring.

``overall = Σ weight_i × component_i`` where every component is a 0–1 score
derived from observable evidence:

=================  ======  ===================================================
Component          Weight  Evidence
=================  ======  ===================================================
Similarity          45 %   TF-IDF cosine similarity of the two documents
Skill match         30 %   Importance-weighted share of job skills found
Education           15 %   Degree level (80 %) + field of study (20 %)
Experience          10 %   Candidate years ÷ required years (capped at 1)
=================  ======  ===================================================
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from src.config import ScoreBands, ScoringWeights
from src.nlp.extractor import SkillAnalysis
from src.nlp.profile_extractor import EducationResult, ExperienceResult
from src.nlp.similarity import SimilarityResult


@dataclass(frozen=True)
class ComponentScore:
    """One weighted component of the ATS score.

    Attributes:
        key: Machine-readable identifier.
        label: Human-readable name.
        score: Raw component score in ``[0, 1]``.
        weight: Component weight in ``[0, 1]``.
        explanation: Evidence that produced the score.
    """

    key: str
    label: str
    score: float
    weight: float
    explanation: tuple[str, ...] = ()

    @property
    def percentage(self) -> float:
        """Component score as a 0–100 percentage."""
        return round(self.score * 100, 1)

    @property
    def contribution(self) -> float:
        """Points (out of 100) this component adds to the overall score."""
        return round(self.score * self.weight * 100, 2)

    @property
    def max_contribution(self) -> float:
        """Maximum points this component could add."""
        return round(self.weight * 100, 2)


@dataclass(frozen=True)
class ATSResult:
    """Final ATS score with a per-component breakdown."""

    overall: float
    band: str
    components: tuple[ComponentScore, ...] = field(default_factory=tuple)

    def component(self, key: str) -> ComponentScore:
        """Return a component by key.

        Raises:
            KeyError: If no component has that key.
        """
        for comp in self.components:
            if comp.key == key:
                return comp
        raise KeyError(key)

    @property
    def weakest(self) -> ComponentScore:
        """Component losing the most points relative to its maximum."""
        return max(self.components, key=lambda c: c.max_contribution - c.contribution)

    def to_dict(self) -> dict:
        """JSON-serialisable representation."""
        return {
            "overall": self.overall,
            "band": self.band,
            "components": [
                {**asdict(c), "percentage": c.percentage, "contribution": c.contribution}
                for c in self.components
            ],
        }


class ATSScorer:
    """Combine component evidence into an explainable ATS score."""

    def __init__(self, weights: ScoringWeights | None = None, bands: ScoreBands | None = None) -> None:
        """Create the scorer.

        Args:
            weights: Component weights (default 45/30/15/10).
            bands: Thresholds used to label the overall score.
        """
        self.weights = weights or ScoringWeights()
        self.bands = bands or ScoreBands()

    def score(
        self,
        similarity: SimilarityResult,
        skills: SkillAnalysis,
        education: EducationResult,
        experience: ExperienceResult,
    ) -> ATSResult:
        """Compute the weighted ATS score.

        Args:
            similarity: TF-IDF cosine similarity result.
            skills: Skill comparison.
            education: Education comparison.
            experience: Experience comparison.

        Returns:
            An :class:`ATSResult` (overall score on a 0–100 scale).
        """
        components = (
            ComponentScore(
                "similarity", "Document Similarity", similarity.score, self.weights.similarity,
                (f"TF-IDF cosine similarity between resume and job description is "
                 f"{similarity.score:.3f} ({similarity.percentage:.1f}%).",),
            ),
            ComponentScore(
                "skills", "Skill Match", skills.weighted_coverage, self.weights.skills,
                self._skill_explanation(skills),
            ),
            ComponentScore(
                "education", "Education Match", education.score, self.weights.education,
                tuple(education.explanation),
            ),
            ComponentScore(
                "experience", "Experience Match", experience.score, self.weights.experience,
                tuple(experience.explanation),
            ),
        )
        overall = round(sum(c.score * c.weight for c in components) * 100, 1)
        return ATSResult(overall=overall, band=self.bands.label(overall), components=components)

    @staticmethod
    def _skill_explanation(skills: SkillAnalysis) -> tuple[str, ...]:
        """Describe how the skill-match score was derived."""
        total = len(skills.job_skills)
        if total == 0:
            return ("No skills from the skills database were found in the job description.",)
        required = sum(js.required for js in skills.job_skills.values())
        lines = [
            f"{len(skills.matched)} of {total} job skills found in the resume "
            f"({required} required, {total - required} preferred).",
            f"Coverage weighted by importance (required skills outweigh preferred "
            f"ones): {skills.weighted_coverage:.0%}.",
        ]
        if skills.missing_required:
            lines.append(f"Missing required: {', '.join(skills.missing_required[:8])}.")
        return tuple(lines)
