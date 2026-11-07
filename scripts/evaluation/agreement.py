"""Inter-annotator agreement for extraction annotations and pair ratings.

Agreement is computed on the **individual** submitted records (schema 2.0),
never on adjudicated ones, and never involves ResumeGuardian output. It measures
how consistently the guidelines are applied; it is not a measure of truth.

Measures follow the pre-registered plan in the Phase 5.2A audit (section 8):

* **Skill extraction:** set-level F1 between annotators (positive specific
  agreement). Cohen's kappa is not used here because extraction has no fixed
  set of negatives (Hripcsak and Rothschild, 2005). Reported for skills inside
  and outside the skill database separately, and at mention level with exact and
  >= 50 % span overlap matching.
* **Categorical labels** (skill context, job importance, education level):
  raw agreement, confusion counts, Cohen's kappa for each annotator pair and
  Krippendorff's alpha (nominal), which handles any number of annotators and
  missing values. With a dominant class (``used``, ``Bachelor``) kappa and
  alpha can be low despite high raw agreement (the prevalence paradox), so raw
  agreement and counts are always reported alongside.
* **Numeric labels** (experience months, years): Bland-Altman mean difference
  and 95 % limits of agreement, the share within +-3 and +-6 months, and
  Krippendorff's alpha (interval).
* **Pair ratings:** Krippendorff's alpha (ordinal) across all raters, exact and
  within-1 agreement and the rating histogram.

**Small samples.** Chance-corrected coefficients are unstable for small n: with
fewer than about 50 units the 95 % interval of alpha spans roughly +-0.15 to
0.25. Below :data:`MIN_UNITS` units kappa and alpha are not reported (``None``
with a note). Raw agreement and F1 are always reported with their n and, from
:data:`MIN_UNITS` documents, with a document-bootstrap interval. No agreement
figure from the illustrative examples means anything.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter
from collections.abc import Callable, Hashable, Iterable, Sequence
from itertools import combinations
from typing import Any

from sklearn.metrics import cohen_kappa_score

from scripts.evaluation import metrics as m
from scripts.evaluation.records import aggregate_job_importance, skill_vocabulary, used_skills
from src.config import DEGREE_LEVELS

#: Minimum number of units for kappa, alpha and bootstrap intervals (provisional, decision D11).
MIN_UNITS = 10
#: Two mention spans match leniently when they overlap by at least this share of the longer span.
SPAN_OVERLAP = 0.5
#: Precedence used to summarise the contexts a skill has in one record.
CONTEXT_PRECEDENCE = ("used", "negated", "aspirational", "incidental")
NONE = "none"

DocKey = tuple[str, str]


# --------------------------------------------------------------------------- #
# Coefficients
# --------------------------------------------------------------------------- #
def _ordinal_delta(counts: Counter[Any]) -> Callable[[Any, Any], float]:
    order = sorted(counts)
    position = {value: index for index, value in enumerate(order)}

    def delta(a: Any, b: Any) -> float:
        low, high = sorted((position[a], position[b]))
        between = sum(counts[order[g]] for g in range(low, high + 1))
        return float((between - (counts[a] + counts[b]) / 2) ** 2)
    return delta


def _nominal_delta(a: Any, b: Any) -> float:
    return 0.0 if a == b else 1.0


def _interval_delta(a: Any, b: Any) -> float:
    return float((a - b) ** 2)


def krippendorff_alpha(units: Iterable[Sequence[Hashable]], level: str = "nominal") -> float | None:
    """Krippendorff's alpha for ``units`` (each the values the coders gave one item).

    Missing values are simply left out of a unit. Units with fewer than two
    values are not pairable and are ignored. ``level`` is ``nominal``,
    ``ordinal`` or ``interval``. Returns ``None`` when alpha is undefined (fewer
    than two pairable values, or no variation at all).
    """
    pairable = [list(unit) for unit in units if len(unit) >= 2]
    counts: Counter[Any] = Counter(value for unit in pairable for value in unit)
    n = sum(counts.values())
    if n < 2 or len(counts) < 2:
        return None
    delta: Callable[[Any, Any], float]
    if level == "nominal":
        delta = _nominal_delta
    elif level == "interval":
        delta = _interval_delta
    elif level == "ordinal":
        delta = _ordinal_delta(counts)
    else:
        raise ValueError(f"unknown level {level!r}")
    observed = sum(sum(delta(a, b) for i, a in enumerate(unit) for j, b in enumerate(unit) if i != j)
                   / (len(unit) - 1) for unit in pairable) / n
    expected = sum(counts[a] * counts[b] * delta(a, b) for a in counts for b in counts) / (n * (n - 1))
    return 1 - observed / expected if expected else None


def cohen_kappa(pairs: Sequence[tuple[Hashable, Hashable]]) -> float | None:
    """Unweighted Cohen's kappa for two coders (``None`` if undefined)."""
    if len({v for pair in pairs for v in pair}) < 2:
        return None
    value = float(cohen_kappa_score([str(a) for a, _ in pairs], [str(b) for _, b in pairs]))
    return None if math.isnan(value) else value


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def _ci(items: Sequence[Any], statistic: Callable[[Sequence[Any]], float | None]) -> list[float] | None:
    if len(items) < MIN_UNITS:
        return None
    interval = m.bootstrap_ci(list(items), statistic)
    return [round(interval[0], 4), round(interval[1], 4)] if interval else None


def _small(n: int, what: str = "units") -> str:
    return f"not reported: {n} {what}; at least {MIN_UNITS} are needed"


def categorical_summary(pairs: Sequence[tuple[Hashable, Hashable]], units: Sequence[Sequence[Hashable]]) -> dict[str, Any]:
    """Raw agreement, confusion counts, mean pairwise kappa and nominal alpha."""
    n = len(pairs)
    agreement = sum(a == b for a, b in pairs) / n if n else None
    confusion = Counter(f"{a} / {b}" if str(a) <= str(b) else f"{b} / {a}" for a, b in pairs)
    result: dict[str, Any] = {"n": n, "raw_agreement": _rounded(agreement),
                              "label_counts": {str(k): v for k, v in sorted(Counter(v for p in pairs for v in p).items())},
                              "confusion": dict(sorted(confusion.items()))}
    if n < MIN_UNITS:
        result.update(cohen_kappa=None, krippendorff_alpha=None, note=_small(n))
    else:
        result.update(cohen_kappa=_rounded(cohen_kappa(pairs)),
                      krippendorff_alpha=_rounded(krippendorff_alpha(units, "nominal")))
    return result


def numeric_summary(pairs: Sequence[tuple[float, float]], units: Sequence[Sequence[float]],
                    tolerances: Sequence[float]) -> dict[str, Any]:
    """Bland-Altman statistics, share within each tolerance and interval alpha."""
    differences = [a - b for a, b in pairs]
    n = len(differences)
    result: dict[str, Any] = {"n": n, "exact_agreement": _rounded(sum(d == 0 for d in differences) / n) if n else None}
    for tolerance in tolerances:
        result[f"within_{tolerance:g}"] = _rounded(sum(abs(d) <= tolerance for d in differences) / n) if n else None
    if n >= 2:
        mean, sd = statistics.fmean(differences), statistics.stdev(differences)
        result["bland_altman"] = {"mean_difference": _rounded(mean), "sd_difference": _rounded(sd),
                                  "limits_of_agreement": [_rounded(mean - 1.96 * sd), _rounded(mean + 1.96 * sd)]}
    if n < MIN_UNITS:
        result.update(krippendorff_alpha=None, note=_small(n))
    else:
        result["krippendorff_alpha"] = _rounded(krippendorff_alpha(units, "interval"))
    return result


# --------------------------------------------------------------------------- #
# Set and span agreement
# --------------------------------------------------------------------------- #
def _f1(counts: Sequence[tuple[int, int, int]]) -> float | None:
    tp, fp, fn = (sum(c[i] for c in counts) for i in range(3))
    return 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None


def set_agreement(per_document: Sequence[tuple[set[str], set[str]]]) -> dict[str, Any]:
    """Pooled F1 between two annotators (symmetric: positive specific agreement).

    Annotator A is treated as the reference, so precision is the share of B's
    items A also has and recall the share of A's items B also has.
    """
    counts = [(len(a & b), len(b - a), len(a - b)) for a, b in per_document]
    tp, fp, fn = (sum(c[i] for c in counts) for i in range(3))
    prf = m.PRF(tp, fp, fn)
    return {"documents": len(counts), "items_a": tp + fn, "items_b": tp + fp, "shared": tp,
            "precision_b_vs_a": _rounded(prf.precision), "recall_b_vs_a": _rounded(prf.recall),
            "f1": _rounded(_f1(counts)), "f1_ci95": _ci(counts, _f1),
            **({} if len(counts) >= MIN_UNITS else {"note": f"interval {_small(len(counts), 'documents')}"})}


def _overlap(a: Sequence[int], b: Sequence[int]) -> float:
    shared = min(a[1], b[1]) - max(a[0], b[0])
    return max(shared, 0) / max(a[1] - a[0], b[1] - b[0])


def match_mentions(a: Sequence[dict[str, Any]], b: Sequence[dict[str, Any]],
                   exact: bool) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """One-to-one matches between two annotators' mentions of the same skill.

    Exact matching needs identical spans; lenient matching needs an overlap of at
    least :data:`SPAN_OVERLAP` of the longer span. Best overlaps are matched first.
    """
    candidates = sorted(((_overlap(x["span"], y["span"]), i, j) for i, x in enumerate(a) for j, y in enumerate(b)
                         if x["skill"] == y["skill"]), key=lambda c: (-c[0], c[1], c[2]))
    used_a: set[int] = set()
    used_b: set[int] = set()
    matches = []
    for overlap, i, j in candidates:
        good = list(a[i]["span"]) == list(b[j]["span"]) if exact else overlap >= SPAN_OVERLAP
        if good and i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            matches.append((a[i], b[j]))
    return matches


def span_agreement(per_document: Sequence[tuple[list[dict[str, Any]], list[dict[str, Any]]]], exact: bool) -> dict[str, Any]:
    """Mention-level F1 between two annotators (skill name and span; context ignored)."""
    counts = []
    for a, b in per_document:
        matched = len(match_mentions(a, b, exact))
        counts.append((matched, len(b) - matched, len(a) - matched))
    return {"mentions_a": sum(c[0] + c[2] for c in counts), "mentions_b": sum(c[0] + c[1] for c in counts),
            "matched": sum(c[0] for c in counts), "f1": _rounded(_f1(counts)), "f1_ci95": _ci(counts, _f1)}


# --------------------------------------------------------------------------- #
# Dataset-level agreement
# --------------------------------------------------------------------------- #
def _highest_completed(record: dict[str, Any]) -> str:
    levels = [e["level"] for e in record.get("education", []) if e["status"] == "completed"]
    return max(levels, key=lambda level: DEGREE_LEVELS[level]) if levels else NONE


def _documents(dataset: Any, folder: str, split: str | None) -> list[tuple[str, dict[str, dict[str, Any]]]]:
    ids = (sorted(dataset.split_ids(split)[0 if folder == "resumes" else 1]) if split
           else sorted(i for f, i in dataset.individual if f == folder))
    return [(item_id, dataset.individual[(folder, item_id)]) for item_id in ids
            if len(dataset.individual.get((folder, item_id), {})) >= 2]


def _annotator_pairs(docs: Sequence[tuple[str, dict[str, dict[str, Any]]]]) -> list[tuple[str, str]]:
    return sorted({pair for _, records in docs for pair in combinations(sorted(records), 2)})


def _per_pair(docs: Sequence[tuple[str, dict[str, dict[str, Any]]]],
              build: Callable[[list[tuple[str, dict[str, Any], dict[str, Any]]]], dict[str, Any]]) -> dict[str, Any]:
    """``build`` applied to the documents each annotator pair both annotated."""
    return {f"{a}~{b}": build([(item_id, records[a], records[b]) for item_id, records in docs
                               if a in records and b in records])
            for a, b in _annotator_pairs(docs)}


def _units(docs: Sequence[tuple[str, dict[str, dict[str, Any]]]], value: Callable[[dict[str, Any]], Any]) -> list[list[Any]]:
    return [[v for record in records.values() if (v := value(record)) is not None] for _, records in docs]


def _skill_context(record: dict[str, Any]) -> dict[str, str]:
    contexts: dict[str, set[str]] = {}
    for mention in record.get("skills", []):
        contexts.setdefault(mention["skill"], set()).add(mention["context"])
    return {skill: next(c for c in CONTEXT_PRECEDENCE if c in found) for skill, found in contexts.items()}


def resume_agreement(docs: Sequence[tuple[str, dict[str, dict[str, Any]]]]) -> dict[str, Any]:
    """Agreement on resume skills, contexts, education and experience."""
    names = skill_vocabulary().names

    def skills(rows: list[tuple[str, dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
        sets = [(used_skills(a["skills"]), used_skills(b["skills"])) for _, a, b in rows]
        mentions = [(a["skills"], b["skills"]) for _, a, b in rows]
        context_pairs = [(x["context"], y["context"]) for _, a, b in rows
                         for x, y in match_mentions(a["skills"], b["skills"], exact=False)]
        return {
            "used_skill_set": set_agreement(sets),
            "used_skill_set_in_database": set_agreement([(a & names, b & names) for a, b in sets]),
            "used_skill_set_outside_database": set_agreement([(a - names, b - names) for a, b in sets]),
            "mentions_exact_span": span_agreement(mentions, exact=True),
            "mentions_overlapping_span": span_agreement(mentions, exact=False),
            "context_on_matched_mentions": categorical_summary(context_pairs, [list(p) for p in context_pairs]),
        }

    def education(rows: list[tuple[str, dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
        levels = [(_highest_completed(a), _highest_completed(b)) for _, a, b in rows]
        result: dict[str, Any] = {"highest_completed_level": categorical_summary(levels, [list(p) for p in levels])}
        for name, value in (("in_progress_levels", lambda r: sorted(e["level"] for e in r.get("education", [])
                                                                     if e["status"] == "in_progress")),
                            ("fields", lambda r: sorted({e["field"] for e in r.get("education", []) if e.get("field")}))):
            same = [value(a) == value(b) for _, a, b in rows]
            result[name] = {"n": len(same), "exact_agreement": _rounded(sum(same) / len(same)) if same else None}
        result["disagreements"] = [item_id for item_id, a, b in rows
                                   if _highest_completed(a) != _highest_completed(b)]
        return result

    def experience(rows: list[tuple[str, dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
        months = [(a["experience_months"], b["experience_months"]) for _, a, b in rows
                  if a.get("experience_months") is not None and b.get("experience_months") is not None]
        stated = [(a.get("stated_years"), b.get("stated_years")) for _, a, b in rows]
        return {
            "experience_months": numeric_summary(months, [list(p) for p in months], (3, 6)),
            "experience_months_missing_for_one": sum((a.get("experience_months") is None)
                                                     != (b.get("experience_months") is None) for _, a, b in rows),
            "stated_years": {"n": len(stated), "exact_agreement": _rounded(
                sum(x == y for x, y in stated) / len(stated)) if stated else None},
        }

    by_pair = _per_pair(docs, lambda rows: {"documents": len(rows), "skills": skills(rows),
                                            "education": education(rows), "experience": experience(rows)})
    return {
        "documents": len(docs),
        "annotators": sorted({a for _, records in docs for a in records}),
        "by_annotator_pair": by_pair,
        "all_annotators": {
            "highest_completed_level_alpha": _alpha(_units(docs, _highest_completed), "nominal"),
            "experience_months_alpha": _alpha(_units(docs, lambda r: r.get("experience_months")), "interval"),
        },
    }


def job_agreement(docs: Sequence[tuple[str, dict[str, dict[str, Any]]]]) -> dict[str, Any]:
    """Agreement on job skills, importance, education requirements and minimum years."""
    def build(rows: list[tuple[str, dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
        importance = [(aggregate_job_importance(a["skills"]), aggregate_job_importance(b["skills"]))
                      for _, a, b in rows]
        shared = [(x[s], y[s]) for x, y in importance for s in sorted(set(x) & set(y))]
        years = [(a["min_years"], b["min_years"]) for _, a, b in rows
                 if a.get("min_years") is not None and b.get("min_years") is not None]

        def same(value: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
            hits = [value(a) == value(b) for _, a, b in rows]
            return {"n": len(hits), "exact_agreement": _rounded(sum(hits) / len(hits)) if hits else None}
        return {
            "documents": len(rows),
            "skill_set": set_agreement([(set(x), set(y)) for x, y in importance]),
            "importance_on_shared_skills": categorical_summary(shared, [list(p) for p in shared]),
            "min_years": {**numeric_summary(years, [list(p) for p in years], (0, 1)),
                          "missing_for_one": sum((a.get("min_years") is None) != (b.get("min_years") is None)
                                                 for _, a, b in rows)},
            "required_levels": same(lambda r: sorted(r["education_requirement"]["required_levels"])),
            "no_degree_required": same(lambda r: r["education_requirement"]["no_degree_required"]),
            "related_field_accepted": same(lambda r: r["education_requirement"].get("related_field_accepted")),
        }

    return {"documents": len(docs), "annotators": sorted({a for _, records in docs for a in records}),
            "by_annotator_pair": _per_pair(docs, build),
            "all_annotators": {"min_years_alpha": _alpha(_units(docs, lambda r: r.get("min_years")), "interval")}}


def _alpha(units: list[list[Any]], level: str) -> dict[str, Any]:
    pairable = [u for u in units if len(u) >= 2]
    if len(pairable) < MIN_UNITS:
        return {"units": len(pairable), "value": None, "note": _small(len(pairable))}
    value = krippendorff_alpha(pairable, level)
    return {"units": len(pairable), "value": _rounded(value), "level": level,
            "ci95": _ci(pairable, lambda sample: krippendorff_alpha(sample, level)),
            **({} if value is not None else {"note": "undefined: no variation in the values"})}


def rating_agreement(pairs: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Krippendorff's alpha (ordinal) over overall ratings, plus exact and within-1 agreement."""
    rated = [p for p in pairs if len(p["ratings"]) >= 2]
    differences = [abs(x["score"] - y["score"]) for p in rated for x, y in combinations(p["ratings"], 2)]
    result: dict[str, Any] = {
        "pairs": len(rated),
        "histogram": {str(k): v for k, v in sorted(Counter(r["score"] for p in rated for r in p["ratings"]).items())},
        "exact_agreement": _rounded(sum(d == 0 for d in differences) / len(differences)) if differences else None,
        "within_1": _rounded(sum(d <= 1 for d in differences) / len(differences)) if differences else None,
    }
    if len(rated) < MIN_UNITS:
        result.update(krippendorff_alpha_ordinal=None, note=_small(len(rated), "rated pairs"))
        return result

    def alpha(sample: list[dict[str, Any]]) -> float | None:
        return krippendorff_alpha([[r["score"] for r in p["ratings"]] for p in sample], "ordinal")
    estimate = m.crossed_bootstrap_ci(rated, lambda p: p["resume_id"], lambda p: p["job_id"], alpha)
    result.update(krippendorff_alpha_ordinal=_rounded(alpha(rated)),
                  ci95=[round(v, 4) for v in estimate.interval] if estimate.interval else None,
                  ci_note=estimate.note)
    return result


def compute(dataset: Any, split: str | None = None) -> dict[str, Any]:
    """Agreement for one split (or every document when ``split`` is None)."""
    notes = [
        "Computed on individual submitted records, before adjudication; ResumeGuardian output is not used.",
        f"Cohen's kappa and Krippendorff's alpha are not reported below {MIN_UNITS} units; F1 and raw "
        f"agreement intervals need {MIN_UNITS} documents. Small samples give unstable coefficients.",
        "Context and importance agreement are conditional on both annotators finding the item.",
    ]
    pairs = dataset.split_pairs(split) if split else dataset.pairs
    result: dict[str, Any] = {"split": split or "all", "notes": notes, "ratings": rating_agreement(pairs)}
    if dataset.schema_version != "2.0":
        notes.insert(0, "Extraction agreement is not available for schema 1.0: it stores one merged record "
                        "per document, not independent annotations.")
        result.update(resumes=None, jobs=None)
        return result
    result["resumes"] = resume_agreement(_documents(dataset, "resumes", split))
    result["jobs"] = job_agreement(_documents(dataset, "jobs", split))
    return result
