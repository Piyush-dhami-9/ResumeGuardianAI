"""TF-IDF feature engineering for resume / job-description pairs."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer

from src.config import TfidfSettings
from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class VectorizationResult:
    """Document vectors produced by :class:`TfidfFeatureExtractor`.

    Attributes:
        resume_vector: 1 × V sparse TF-IDF vector for the resume.
        job_vector: 1 × V sparse TF-IDF vector for the job description.
        feature_names: Vocabulary (length V) aligned with vector columns.
    """

    resume_vector: csr_matrix
    job_vector: csr_matrix
    feature_names: np.ndarray

    @property
    def vocabulary_size(self) -> int:
        """Number of distinct terms (unigrams + bigrams)."""
        return int(self.feature_names.shape[0])

    def top_terms(self, which: str = "job", n: int = 15) -> list[tuple[str, float]]:
        """Return the ``n`` highest-weighted terms of one document.

        Args:
            which: ``"job"`` or ``"resume"``.
            n: Number of terms to return.
        """
        vector = self.job_vector if which == "job" else self.resume_vector
        dense = vector.toarray().ravel()
        if dense.size == 0:
            return []
        order = np.argsort(dense)[::-1][:n]
        return [(str(self.feature_names[i]), float(dense[i])) for i in order if dense[i] > 0]

    def missing_job_terms(self, n: int = 15) -> list[tuple[str, float]]:
        """High-weight job terms that do not appear in the resume at all."""
        job = self.job_vector.toarray().ravel()
        resume = self.resume_vector.toarray().ravel()
        if job.size == 0:
            return []
        mask = (job > 0) & (resume == 0)
        order = [i for i in np.argsort(job)[::-1] if mask[i]][:n]
        return [(str(self.feature_names[i]), float(job[i])) for i in order]

    def shared_terms(self, n: int = 15) -> list[tuple[str, float]]:
        """Terms present in both documents ranked by their combined contribution."""
        job = self.job_vector.toarray().ravel()
        resume = self.resume_vector.toarray().ravel()
        if job.size == 0:
            return []
        contribution = job * resume
        order = [i for i in np.argsort(contribution)[::-1] if contribution[i] > 0][:n]
        return [(str(self.feature_names[i]), float(contribution[i])) for i in order]


class TfidfFeatureExtractor:
    """Fit a TF-IDF model on a resume + job description and return their vectors.

    The extractor expects *preprocessed* text (see
    :class:`src.nlp.preprocess.TextPreprocessor`), so the vectorizer itself does
    no lowercasing or stopword removal.
    """

    def __init__(self, settings: TfidfSettings | None = None) -> None:
        """Create the extractor.

        Args:
            settings: TF-IDF hyper-parameters (defaults from :mod:`src.config`).
        """
        self.settings = settings or TfidfSettings()
        self._vectorizer: TfidfVectorizer | None = None

    def _build_vectorizer(self) -> TfidfVectorizer:
        """Instantiate a fresh scikit-learn vectorizer."""
        return TfidfVectorizer(
            lowercase=False,
            token_pattern=r"(?u)\b\w+\b",
            ngram_range=self.settings.ngram_range,
            sublinear_tf=self.settings.sublinear_tf,
            min_df=self.settings.min_df,
            max_features=self.settings.max_features,
            norm="l2",
        )

    @property
    def vectorizer(self) -> TfidfVectorizer:
        """The fitted scikit-learn vectorizer.

        Raises:
            RuntimeError: If :meth:`fit_transform` has not been called.
        """
        if self._vectorizer is None:
            raise RuntimeError("Vectorizer has not been fitted yet")
        return self._vectorizer

    def fit_transform(self, resume_text: str, job_text: str) -> VectorizationResult:
        """Fit on both documents and return their TF-IDF vectors.

        Args:
            resume_text: Preprocessed resume text.
            job_text: Preprocessed job-description text.

        Returns:
            A :class:`VectorizationResult`. If both documents are empty after
            preprocessing, zero-length vectors are returned instead of raising.
        """
        self._vectorizer = self._build_vectorizer()
        try:
            matrix = self._vectorizer.fit_transform([resume_text, job_text])
        except ValueError:  # "empty vocabulary" – both documents empty
            logger.warning("Empty vocabulary after preprocessing; returning zero vectors")
            empty = csr_matrix((1, 0), dtype=np.float64)
            return VectorizationResult(empty, empty.copy(), np.array([], dtype=object))

        result = VectorizationResult(
            resume_vector=matrix[0],
            job_vector=matrix[1],
            feature_names=self._vectorizer.get_feature_names_out(),
        )
        logger.info("TF-IDF vocabulary size: %d", result.vocabulary_size)
        return result

    def transform(self, text: str) -> csr_matrix:
        """Vectorize an additional document with the already-fitted vocabulary."""
        return self.vectorizer.transform([text])
