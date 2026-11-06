"""Cosine-similarity engine for comparing document vectors."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.sparse import spmatrix
from sklearn.metrics.pairwise import cosine_similarity


@dataclass(frozen=True)
class SimilarityResult:
    """Cosine similarity expressed both raw (0–1) and as a percentage (0–100)."""

    score: float

    @property
    def percentage(self) -> float:
        """Similarity as a percentage rounded to two decimals."""
        return round(self.score * 100, 2)


class SimilarityEngine:
    """Compute cosine similarity between two vectors."""

    @staticmethod
    def compare(vector_a: spmatrix | np.ndarray, vector_b: spmatrix | np.ndarray) -> SimilarityResult:
        """Return the cosine similarity of two 1 × N vectors.

        Zero-length or all-zero vectors yield a similarity of ``0.0`` instead of
        raising or producing ``NaN``.

        Args:
            vector_a: First vector (sparse or dense).
            vector_b: Second vector with the same dimensionality.

        Returns:
            A :class:`SimilarityResult` with ``score`` clipped to ``[0, 1]``.

        Raises:
            ValueError: If the vectors have different dimensionality.
        """
        if vector_a.shape[-1] != vector_b.shape[-1]:
            raise ValueError(
                f"Vector dimensions differ: {vector_a.shape} vs {vector_b.shape}"
            )
        if vector_a.shape[-1] == 0:
            return SimilarityResult(0.0)
        value = float(cosine_similarity(vector_a, vector_b)[0, 0])
        if np.isnan(value):
            value = 0.0
        return SimilarityResult(float(np.clip(value, 0.0, 1.0)))


def cosine_similarity_score(vector_a: spmatrix | np.ndarray, vector_b: spmatrix | np.ndarray) -> float:
    """Functional shortcut returning the raw 0–1 cosine similarity."""
    return SimilarityEngine.compare(vector_a, vector_b).score


def similarity_percentage(score: float) -> float:
    """Convert a raw 0–1 similarity into a 0–100 percentage."""
    return round(max(0.0, min(1.0, score)) * 100, 2)
