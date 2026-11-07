"""Run the unchanged application against an annotated dataset and compute metrics.

The harness only *calls* application components; it never alters scoring,
extraction or preprocessing.
"""

from __future__ import annotations

import subprocess
from collections import Counter
from datetime import date, datetime, timezone
from functools import lru_cache
from typing import Any

from scripts.evaluation import metrics as m
from scripts.evaluation.dataset import PROJECT_ROOT, Dataset, extract_text, test_split_checksum
from src.config import DEFAULT_CONFIG, DEGREE_LEVELS
from src.nlp.profile_extractor import EducationExtractor, ExperienceExtractor
from src.parser.parser import ParsedDocument
from src.pipeline import ResumeAnalyzer

EXPERIENCE_TOLERANCE_MONTHS = 6
NDCG_K = 5


class EvaluationRefused(RuntimeError):
    """Raised when evaluation would break the dataset's rules (e.g. test split)."""


@lru_cache(maxsize=32)
def analyzer_as_of(reference: date) -> ResumeAnalyzer:
    """A ResumeAnalyzer whose date-dependent extractors use ``reference`` as "today".

    Only the education ("expected 2027", future graduation years) and experience
    ("- Present", two-digit years) extractors read the calendar. Production builds
    them with the real current date; here they are rebuilt with the annotation's
    date so results do not depend on when the harness runs. Nothing else in the
    analyzer, and nothing in the application, is changed.
    """
    analyzer = ResumeAnalyzer(DEFAULT_CONFIG)
    analyzer.education_extractor = EducationExtractor(DEFAULT_CONFIG.policy, today=reference)
    analyzer.experience_extractor = ExperienceExtractor(DEFAULT_CONFIG.policy, today=reference)
    return analyzer


def reference_date(annotation: dict[str, Any]) -> date:
    """The date a document's annotation is evaluated as of."""
    return date.fromisoformat(annotation["annotation"]["annotated_on"])


def evidence_level(dataset: Dataset, split: str) -> tuple[str, str]:
    """Classify how much the numbers can be trusted, with an explanation."""
    resumes, jobs = dataset.split_ids(split)
    statuses = Counter(item["annotation"]["status"] for item in
                       [dataset.resumes[i] for i in resumes if i in dataset.resumes]
                       + [dataset.jobs[i] for i in jobs if i in dataset.jobs])
    if dataset.manifest["provenance"] == "illustrative" or statuses.get("illustrative"):
        return "illustrative", ("ILLUSTRATIVE DATA: these annotations only demonstrate the format. "
                                "The numbers below are NOT accuracy measurements.")
    if statuses.get("draft") or statuses.get("single") or statuses.get("double"):
        return "preliminary", ("PRELIMINARY: some annotations are draft, single-annotator or not yet "
                               "adjudicated. Treat the numbers as indicative only.")
    return "adjudicated", "All annotations in this split are adjudicated."


def _git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT, capture_output=True,
                             text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def _rounded(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(value, digits)


def _ci(items: list[Any], statistic: Any) -> list[float] | None:
    interval = m.bootstrap_ci(items, statistic)
    return None if interval is None else [round(interval[0], 4), round(interval[1], 4)]


def evaluate(dataset: Dataset, split: str = "dev", allow_test: bool = False) -> dict[str, Any]:
    """Evaluate one split and return a JSON-serialisable metrics document."""
    if split == "test":
        if not allow_test:
            raise EvaluationRefused("The test split is held out. Pass allow_test=True (CLI: "
                                    "--use-test-split) only for a final, pre-registered run.")
        if not dataset.manifest["splits"]["test"].get("frozen"):
            raise EvaluationRefused("Freeze the test split first (scripts/evaluate.py --freeze-test).")
        if test_split_checksum(dataset) != dataset.manifest["splits"]["test"].get("sha256"):
            raise EvaluationRefused("The frozen test split has been modified.")

    resume_ids, job_ids = dataset.split_ids(split)
    # Date-independent components (skills); date-dependent ones are always built
    # with an annotation's reference date below.
    analyzer = ResumeAnalyzer(DEFAULT_CONFIG)
    texts: dict[tuple[str, str], str] = {}
    errors: dict[str, list[dict[str, Any]]] = {"resume_skills": [], "job_skills": [],
                                               "education": [], "experience": []}

    # ---------------------------------------------------------------- resumes
    skill_prf: list[m.PRF] = []
    context_fp = 0
    edu_level: list[tuple[str | None, str | None]] = []
    edu_pursuing: list[tuple[frozenset[str], frozenset[str]]] = []
    exp_pairs: list[tuple[float, float]] = []
    not_in_db: Counter[str] = Counter()
    db_names = {s.name for s in analyzer.skill_extractor.database.skills}
    for rid in resume_ids:
        ann = dataset.resumes[rid]
        text = extract_text(dataset.root, "resumes", ann["document"])
        texts[("resumes", rid)] = text
        as_of = reference_date(ann)

        predicted = set(analyzer.skill_extractor.extract(text))
        used = {s["skill"] for s in ann["skills"] if s["context"] == "used"}
        non_used_only = {s["skill"] for s in ann["skills"]} - used
        not_in_db.update(s for s in used if s not in db_names)
        prf = m.set_prf(predicted, used)
        skill_prf.append(prf)
        context_fp += len(predicted & non_used_only)
        if prf.fp or prf.fn:
            errors["resume_skills"].append({"id": rid, "false_positives": sorted(predicted - used),
                                            "false_negatives": sorted(used - predicted),
                                            "context_errors": sorted(predicted & non_used_only)})

        edu = EducationExtractor(DEFAULT_CONFIG.policy, today=as_of).analyze(text, "")
        completed = [e["level"] for e in ann["education"] if e["status"] == "completed"]
        gold_level = max(completed, key=lambda lvl: DEGREE_LEVELS[lvl]) if completed else None
        gold_pursuing = frozenset(e["level"] for e in ann["education"] if e["status"] == "in_progress")
        edu_level.append((edu.highest_level, gold_level))
        edu_pursuing.append((frozenset(edu.pursuing_degrees), gold_pursuing))
        if edu.highest_level != gold_level or frozenset(edu.pursuing_degrees) != gold_pursuing:
            errors["education"].append({"id": rid, "predicted_level": edu.highest_level,
                                        "gold_level": gold_level,
                                        "predicted_in_progress": sorted(edu.pursuing_degrees),
                                        "gold_in_progress": sorted(gold_pursuing)})

        if ann["experience_months"] is not None:
            exp = ExperienceExtractor(DEFAULT_CONFIG.policy, today=as_of).analyze(text, "")
            exp_pairs.append((exp.timeline_months, ann["experience_months"]))
            if abs(exp.timeline_months - ann["experience_months"]) > EXPERIENCE_TOLERANCE_MONTHS:
                errors["experience"].append({"id": rid, "predicted_months": exp.timeline_months,
                                             "gold_months": ann["experience_months"],
                                             "detected_ranges": exp.date_ranges})

    # ------------------------------------------------------------------- jobs
    job_prf: list[m.PRF] = []
    importance: list[tuple[str, str]] = []
    negated_leaks = 0
    req_level: list[tuple[str | None, str | None]] = []
    no_degree: list[tuple[bool, bool]] = []
    min_years: list[tuple[float | None, float | None]] = []
    for jid in job_ids:
        ann = dataset.jobs[jid]
        text = extract_text(dataset.root, "jobs", ann["document"])
        texts[("jobs", jid)] = text
        predicted_jobs = analyzer.skill_extractor.extract_job_skills(text)
        gold_imp = {s["skill"]: s["importance"] for s in ann["skills"]}
        gold = {k for k, v in gold_imp.items() if v != "negated"}
        negated = {k for k, v in gold_imp.items() if v == "negated"} - gold
        prf = m.set_prf(set(predicted_jobs), gold)
        job_prf.append(prf)
        negated_leaks += len(set(predicted_jobs) & negated)
        for name in set(predicted_jobs) & gold:
            importance.append(("required" if predicted_jobs[name].required else "preferred", gold_imp[name]))
        if prf.fp or prf.fn:
            errors["job_skills"].append({"id": jid, "false_positives": sorted(set(predicted_jobs) - gold),
                                         "false_negatives": sorted(gold - set(predicted_jobs)),
                                         "negated_but_extracted": sorted(set(predicted_jobs) & negated)})
        job_as_of = reference_date(ann)
        edu = EducationExtractor(DEFAULT_CONFIG.policy, today=job_as_of).analyze("", text)
        levels = ann["education_requirement"]["required_levels"]
        gold_req = min(levels, key=lambda lvl: DEGREE_LEVELS[lvl]) if levels else None
        req_level.append((edu.required_level, gold_req))
        no_degree.append((edu.no_degree_required, ann["education_requirement"]["no_degree_required"]))
        min_years.append((ExperienceExtractor(DEFAULT_CONFIG.policy, today=job_as_of).required_years(text),
                          ann["min_years"]))

    # ------------------------------------------------------------------ pairs
    pairs = [p for p in dataset.split_pairs(split) if p["adjudicated"] is not None]
    rated: list[dict[str, Any]] = []
    for pair in pairs:
        resume = ParsedDocument(texts[("resumes", pair["resume_id"])], pair["resume_id"], "eval")
        job = ParsedDocument(texts[("jobs", pair["job_id"])], pair["job_id"], "eval")
        # The resume's annotation date: "present" roles and in-progress degrees
        # are judged as of the day the annotator read the document.
        as_of = reference_date(dataset.resumes[pair["resume_id"]])
        result = analyzer_as_of(as_of).analyze(resume, job)
        rated.append({"resume_id": pair["resume_id"], "job_id": pair["job_id"],
                      "reference_date": as_of.isoformat(),
                      "ats": result.ats.overall, "similarity": round(result.similarity.score, 4),
                      "adjudicated": pair["adjudicated"]})
    ats = [r["ats"] for r in rated]
    sims = [r["similarity"] for r in rated]
    gold_r = [float(r["adjudicated"]) for r in rated]
    ndcgs, pair_correct, pair_total = [], 0.0, 0
    for jid in sorted({r["job_id"] for r in rated}):
        group = [r for r in rated if r["job_id"] == jid]
        if len(group) >= 2:
            score = m.ndcg_at_k([g["ats"] for g in group], [g["adjudicated"] for g in group], NDCG_K)
            if score is not None:
                ndcgs.append(score)
            acc, n = m.pairwise_accuracy([g["ats"] for g in group], [g["adjudicated"] for g in group])
            if acc is not None:
                pair_correct += acc * n
                pair_total += n
    rater_scores: dict[str, dict[str, int]] = {}
    for pair in dataset.split_pairs(split):
        for rating in pair["ratings"]:
            rater_scores.setdefault(rating["rater"], {})[f"{pair['resume_id']}|{pair['job_id']}"] = rating["score"]
    kappa, kappa_pairs = m.mean_pairwise_kappa(rater_scores)

    level, banner = evidence_level(dataset, split)
    micro = m.micro_prf(skill_prf)
    job_micro = m.micro_prf(job_prf)
    return {
        "meta": {
            "dataset": dataset.manifest["name"], "dataset_version": dataset.manifest["version"],
            "provenance": dataset.manifest["provenance"], "split": split,
            "evidence_level": level, "banner": banner,
            "guidelines_version": dataset.manifest["guidelines_version"],
            "commit": _git_commit(), "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "counts": {"resumes": len(resume_ids), "jobs": len(job_ids), "rated_pairs": len(rated)},
        },
        "resume_skills": {
            **{k: _rounded(v) if isinstance(v, float) else v for k, v in micro.as_dict().items()},
            "macro_f1": _rounded(m.macro_f1(skill_prf)),
            "micro_f1_ci95": _ci(skill_prf, lambda s: m.micro_prf(s).f1),
            "context_false_positives": context_fp,
            "gold_skills_not_in_database": dict(not_in_db.most_common()),
        },
        "job_skills": {
            **{k: _rounded(v) if isinstance(v, float) else v for k, v in job_micro.as_dict().items()},
            "importance_accuracy": _rounded(m.accuracy(importance)),
            "importance_n": len(importance),
            "negated_skills_extracted": negated_leaks,
        },
        "education": {
            "highest_completed_level_accuracy": _rounded(m.accuracy(edu_level)), "n": len(edu_level),
            "in_progress_set_accuracy": _rounded(m.accuracy(edu_pursuing)),
            "job_required_level_accuracy": _rounded(m.accuracy(req_level)), "jobs_n": len(req_level),
            "no_degree_required_accuracy": _rounded(m.accuracy(no_degree)),
        },
        "experience": {
            "timeline_mae_months": _rounded(m.mean_absolute_error(exp_pairs), 2), "n": len(exp_pairs),
            f"within_{EXPERIENCE_TOLERANCE_MONTHS}_months": _rounded(m.within(exp_pairs, EXPERIENCE_TOLERANCE_MONTHS)),
            "job_min_years_accuracy": _rounded(m.accuracy(min_years)),
        },
        "relevance": {
            "n_pairs": len(rated),
            "spearman_ats_vs_rating": _rounded(m.spearman(ats, gold_r)),
            "spearman_ats_ci95": _ci(list(zip(ats, gold_r)), lambda s: m.spearman([a for a, _ in s], [g for _, g in s])),
            "spearman_similarity_vs_rating": _rounded(m.spearman(sims, gold_r)),
            f"mean_ndcg_at_{NDCG_K}": _rounded(sum(ndcgs) / len(ndcgs)) if ndcgs else None,
            "pairwise_ranking_accuracy": _rounded(pair_correct / pair_total) if pair_total else None,
            "pairwise_comparisons": pair_total,
            "inter_rater_quadratic_kappa": _rounded(kappa), "rater_pairs": kappa_pairs,
            "scores": rated,
        },
        "errors": errors,
    }

