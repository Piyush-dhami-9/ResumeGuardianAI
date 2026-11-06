"""End-to-end analysis pipeline: parse → preprocess → vectorize → score → advise."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from src.config import DEFAULT_CONFIG, AppConfig
from src.nlp.extractor import (
    SkillAnalysis,
    SkillDatabase,
    SkillExtractor,
    load_skill_database,
)
from src.nlp.preprocess import DEFAULT_PROTECTED_TERMS, TextPreprocessor
from src.nlp.profile_extractor import (
    EducationExtractor,
    EducationResult,
    ExperienceExtractor,
    ExperienceResult,
)
from src.nlp.similarity import SimilarityEngine, SimilarityResult
from src.nlp.vectorizer import TfidfFeatureExtractor, VectorizationResult
from src.parser.base_reader import DocumentSource
from src.parser.parser import (
    DocumentParser,
    ParsedDocument,
    build_job_parser,
    build_resume_parser,
)
from src.scoring.ats_score import ATSResult, ATSScorer
from src.scoring.quality import ResumeQuality, assess_resume_quality
from src.scoring.recommendation import RecommendationEngine, RecommendationReport
from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class AnalysisResult:
    """Everything produced by one resume ↔ job analysis."""

    resume: ParsedDocument
    job: ParsedDocument
    processed_resume: str
    processed_job: str
    vectors: VectorizationResult
    similarity: SimilarityResult
    skills: SkillAnalysis
    education: EducationResult
    experience: ExperienceResult
    quality: ResumeQuality
    ats: ATSResult
    recommendations: RecommendationReport
    elapsed_seconds: float

    def to_dict(self) -> dict:
        """JSON-serialisable summary (raw texts and vectors omitted)."""
        return {
            "resume": {"name": self.resume.source_name, "type": self.resume.file_type,
                       "words": self.resume.word_count},
            "job": {"name": self.job.source_name, "type": self.job.file_type,
                    "words": self.job.word_count},
            "ats": self.ats.to_dict(),
            "similarity": {"score": round(self.similarity.score, 4),
                           "percentage": self.similarity.percentage},
            "skills": {
                "matched": self.skills.matched,
                "missing": self.skills.missing,
                "missing_required": self.skills.missing_required,
                "additional": self.skills.additional,
                "weighted_coverage": round(self.skills.weighted_coverage, 4),
            },
            "education": {
                "highest_level": self.education.highest_level,
                "required_level": self.education.required_level,
                "pursuing_degrees": self.education.pursuing_degrees,
                "preferred_degrees": self.education.preferred_degrees,
                "no_degree_required": self.education.no_degree_required,
                "resume_fields": self.education.resume_fields,
                "job_fields": self.education.job_fields,
                "score": self.education.score,
            },
            "experience": {
                "resume_years": self.experience.resume_years,
                "stated_years": self.experience.stated_years,
                "timeline_months": self.experience.timeline_months,
                "required_years": self.experience.required_years,
                "date_ranges": self.experience.date_ranges,
                "score": self.experience.score,
            },
            "recommendations": self.recommendations.to_dict(),
            "top_job_terms": self.vectors.top_terms("job", 15),
            "elapsed_seconds": round(self.elapsed_seconds, 3),
        }


class ResumeAnalyzer:
    """Facade that runs the complete ResumeGuardian AI pipeline.

    Example:
        >>> analyzer = ResumeAnalyzer()
        >>> result = analyzer.analyze_files("data/resumes/resume_data_scientist.txt",
        ...                                 "data/jobs/job_data_scientist.txt")
        >>> 0 <= result.ats.overall <= 100
        True
    """

    def __init__(self, config: AppConfig = DEFAULT_CONFIG) -> None:
        """Wire up every component from a single configuration object."""
        self.config = config
        database = load_skill_database(str(config.skills_db_path))
        self.resume_parser: DocumentParser = build_resume_parser()
        self.job_parser: DocumentParser = build_job_parser()
        self.skill_extractor = SkillExtractor(database, config.policy)
        self.preprocessor = TextPreprocessor(
            protected_terms=DEFAULT_PROTECTED_TERMS | self._skill_tokens(database)
        )
        self.vectorizer = TfidfFeatureExtractor(config.tfidf)
        self.similarity_engine = SimilarityEngine()
        self.education_extractor = EducationExtractor(config.policy)
        self.experience_extractor = ExperienceExtractor(config.policy)
        self.scorer = ATSScorer(config.weights, config.bands)
        self.recommender = RecommendationEngine()

    @staticmethod
    def _skill_tokens(database: SkillDatabase) -> frozenset[str]:
        """Single-word skill tokens that must survive lemmatization unchanged."""
        tokens: set[str] = set()
        for skill in database.skills:
            normalized = TextPreprocessor.protect_tech_terms(skill.name.lower())
            tokens.update(re.findall(r"[a-z0-9]+", normalized))
        return frozenset(tokens)

    # ------------------------------------------------------------ entry points
    def analyze_files(self, resume: DocumentSource, job: DocumentSource,
                      resume_name: str | None = None, job_name: str | None = None) -> AnalysisResult:
        """Parse two documents (path, bytes or upload) and analyze them."""
        return self.analyze(self.resume_parser.parse(resume, resume_name),
                            self.job_parser.parse(job, job_name))

    def analyze_text(self, resume_text: str, job_text: str) -> AnalysisResult:
        """Analyze two raw text strings."""
        return self.analyze(DocumentParser.parse_text(resume_text, "resume (text)"),
                            DocumentParser.parse_text(job_text, "job description (text)"))

    def analyze(self, resume: ParsedDocument, job: ParsedDocument) -> AnalysisResult:
        """Run every pipeline stage on already-parsed documents."""
        started = time.perf_counter()
        processed_resume = self.preprocessor.preprocess(resume.text)
        processed_job = self.preprocessor.preprocess(job.text)

        vectors = self.vectorizer.fit_transform(processed_resume, processed_job)
        similarity = self.similarity_engine.compare(vectors.resume_vector, vectors.job_vector)
        skills = self.skill_extractor.analyze(resume.text, job.text)
        education = self.education_extractor.analyze(resume.text, job.text)
        experience = self.experience_extractor.analyze(resume.text, job.text)
        quality = assess_resume_quality(resume.text)

        ats = self.scorer.score(similarity, skills, education, experience)
        recommendations = self.recommender.generate(
            skills, similarity, education, experience, quality, vectors)
        elapsed = time.perf_counter() - started
        logger.info("Analysis complete: ATS %.1f (%s) in %.2fs", ats.overall, ats.band, elapsed)

        return AnalysisResult(
            resume=resume, job=job, processed_resume=processed_resume,
            processed_job=processed_job, vectors=vectors, similarity=similarity,
            skills=skills, education=education, experience=experience, quality=quality,
            ats=ats, recommendations=recommendations, elapsed_seconds=elapsed,
        )
