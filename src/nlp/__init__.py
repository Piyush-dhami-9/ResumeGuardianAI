"""NLP components: preprocessing, TF-IDF, similarity and information extraction."""

from src.nlp.extractor import SkillAnalysis, SkillDatabase, SkillExtractor
from src.nlp.preprocess import TextPreprocessor, preprocess_text
from src.nlp.profile_extractor import (
    EducationExtractor,
    EducationResult,
    ExperienceExtractor,
    ExperienceResult,
)
from src.nlp.similarity import SimilarityEngine, SimilarityResult
from src.nlp.vectorizer import TfidfFeatureExtractor, VectorizationResult

__all__ = [
    "EducationExtractor", "EducationResult", "ExperienceExtractor", "ExperienceResult",
    "SimilarityEngine", "SimilarityResult", "SkillAnalysis", "SkillDatabase",
    "SkillExtractor", "TextPreprocessor", "TfidfFeatureExtractor", "VectorizationResult",
    "preprocess_text",
]
