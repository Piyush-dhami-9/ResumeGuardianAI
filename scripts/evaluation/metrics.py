"""Metric functions used by the evaluation harness.

All functions return ``None`` when a metric is undefined (e.g. no gold items)
instead of inventing a value.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from scipy.stats import spearmanr
from sklearn.metrics import cohen_kappa_score


@dataclass(frozen=True)
class PRF:
    """Precision, recall and F1 from counts (None when undefined)."""

    tp: int
    fp: int
    fn: int

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None:
            return None
        return 2 * p * r / (p + r) if p + r else 0.0

    def as_dict(self) -> dict[str, float | int | None]:
        return {"tp": self.tp, "fp": self.fp, "fn": self.fn,
                "precision": self.precision, "recall": self.recall, "f1": self.f1}


def set_prf(predicted: set[str], gold: set[str]) -> PRF:
    """Counts for one document's predicted vs. gold set."""
    return PRF(len(predicted & gold), len(predicted - gold), len(gold - predicted))


def micro_prf(per_doc: Sequence[PRF]) -> PRF:
    """Pool counts across documents."""
    return PRF(sum(p.tp for p in per_doc), sum(p.fp for p in per_doc), sum(p.fn for p in per_doc))


def macro_f1(per_doc: Sequence[PRF]) -> float | None:
    """Mean of per-document F1 over documents where F1 is defined."""
    values = [p.f1 for p in per_doc if p.f1 is not None]
    return sum(values) / len(values) if values else None


def accuracy(pairs: Sequence[tuple[object, object]]) -> float | None:
    """Share of (predicted, gold) pairs that are equal."""
    return sum(p == g for p, g in pairs) / len(pairs) if pairs else None


def mean_absolute_error(pairs: Sequence[tuple[float, float]]) -> float | None:
    """MAE of (predicted, gold) pairs."""
    return sum(abs(p - g) for p, g in pairs) / len(pairs) if pairs else None


def within(pairs: Sequence[tuple[float, float]], tolerance: float) -> float | None:
    """Share of predictions within ``tolerance`` of gold."""
    return sum(abs(p - g) <= tolerance for p, g in pairs) / len(pairs) if pairs else None


def spearman(x: Sequence[float], y: Sequence[float]) -> float | None:
    """Spearman's rho; None for fewer than 3 points or constant input."""
    if len(x) < 3 or len(set(x)) < 2 or len(set(y)) < 2:
        return None
    value = float(spearmanr(x, y).statistic)
    return None if math.isnan(value) else value


def ndcg_at_k(scores: Sequence[float], gains: Sequence[float], k: int) -> float | None:
    """NDCG@k of ranking items by ``scores`` against graded ``gains``."""
    if not scores:
        return None
    def dcg(values: Sequence[float]) -> float:
        return sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(values[:k]))
    ranked = [g for _, g in sorted(zip(scores, gains), key=lambda t: -t[0])]
    ideal = dcg(sorted(gains, reverse=True))
    return dcg(ranked) / ideal if ideal else None


def pairwise_accuracy(scores: Sequence[float], gains: Sequence[float]) -> tuple[float | None, int]:
    """Share of differently-rated item pairs that ``scores`` order correctly."""
    correct = total = 0
    for i in range(len(scores)):
        for j in range(i + 1, len(scores)):
            if gains[i] == gains[j]:
                continue
            total += 1
            correct += (scores[i] - scores[j]) * (gains[i] - gains[j]) > 0
    return (correct / total if total else None), total


def mean_pairwise_kappa(ratings: dict[str, dict[str, int]]) -> tuple[float | None, int]:
    """Mean quadratic-weighted Cohen's kappa over rater pairs.

    Args:
        ratings: rater -> {item_id: score}.

    Returns:
        (mean kappa, number of rater pairs with at least 2 shared items).
    """
    raters = sorted(ratings)
    values: list[float] = []
    for i, a in enumerate(raters):
        for b in raters[i + 1:]:
            shared = sorted(set(ratings[a]) & set(ratings[b]))
            if len(shared) < 2:
                continue
            x, y = [ratings[a][s] for s in shared], [ratings[b][s] for s in shared]
            if len(set(x) | set(y)) < 2:
                continue
            value = cohen_kappa_score(x, y, weights="quadratic", labels=[0, 1, 2, 3, 4])
            if not math.isnan(value):
                values.append(float(value))
    return (sum(values) / len(values) if values else None), len(values)


def bootstrap_ci(items: Sequence[object], statistic: Callable[[Sequence[object]], float | None],
                 resamples: int = 1000, seed: int = 0) -> tuple[float, float] | None:
    """95% percentile bootstrap interval over ``items`` (None if too few items)."""
    if len(items) < 3:
        return None
    rng = random.Random(seed)
    values = [v for _ in range(resamples)
              if (v := statistic([items[rng.randrange(len(items))] for _ in items])) is not None]
    if len(values) < resamples // 2:
        return None
    values.sort()
    return values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]
