"""Run the unchanged application against an annotated dataset and compute metrics.

The harness only *calls* application components; it never alters scoring,
extraction or preprocessing.
"""

from __future__ import annotations

import subprocess
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import asdict
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from scripts.evaluation import agreement, audit, decisions, durations, heldout, snapshots
from scripts.evaluation import metrics as m
from scripts.evaluation.dataset import (
    PROJECT_ROOT,
    Dataset,
    extract_text,
    test_split_checksum,
)
from scripts.evaluation.records import aggregate_job_importance, skill_vocabulary, skills_db_sha256, used_skills
from src.config import DEFAULT_CONFIG, DEGREE_LEVELS
from src.nlp.profile_extractor import FIELDS_OF_STUDY, EducationExtractor, ExperienceExtractor
from src.parser.parser import ParsedDocument
from src.pipeline import ResumeAnalyzer

EXPERIENCE_TOLERANCE_MONTHS = 6
NDCG_K = 5
BOOTSTRAP_RESAMPLES = 1000
BOOTSTRAP_SEED = 0
#: Categories with less reference support than this are listed with n but no metric values.
MIN_CATEGORY_SUPPORT = 10
#: Minimum distinct resumes and jobs for the crossed (resume x job) bootstrap interval.
MIN_CLUSTERS = (5, 3)
#: Pairs needed before a component-level or per-family correlation is reported.
MIN_COMPONENT_PAIRS = 10
#: Application field-of-study vocabulary (fields outside it measure coverage, not extraction).
FIELD_VOCABULARY = frozenset(FIELDS_OF_STUDY)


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
    block = annotation["annotation"]
    return date.fromisoformat(block.get("reference_date") or block["annotated_on"])


def evaluation_config(allow_test: bool = False) -> dict[str, Any]:
    """Everything that determines the numbers, recorded with each run."""
    return {
        "experience_tolerance_months": EXPERIENCE_TOLERANCE_MONTHS, "ndcg_k": NDCG_K,
        "bootstrap": {"resamples": BOOTSTRAP_RESAMPLES, "seed": BOOTSTRAP_SEED,
                      "skills": "documents resampled", "relevance": "crossed resume x job (pigeonhole)"},
        "min_category_support": MIN_CATEGORY_SUPPORT, "min_clusters_resumes_jobs": list(MIN_CLUSTERS),
        "min_component_pairs": MIN_COMPONENT_PAIRS,
        "weights": DEFAULT_CONFIG.weights.as_dict(), "policy": asdict(DEFAULT_CONFIG.policy),
        "bands": asdict(DEFAULT_CONFIG.bands),
        "tfidf": {k: list(v) if isinstance(v, tuple) else v for k, v in asdict(DEFAULT_CONFIG.tfidf).items()},
        "skills_db_sha256": skills_db_sha256(), "allow_test": allow_test,
        "extractor_code_sha256": snapshots.extractor_code_sha256(),
        "agreement_min_units": agreement.MIN_UNITS,
    }


# --------------------------------------------------------------------------- #
# Evidence level
# --------------------------------------------------------------------------- #
def pair_status(pair: dict[str, Any]) -> str:
    """adjudicated (≥2 independent ratings + outcome), rated, or unrated."""
    raters = {r["rater"] for r in pair["ratings"]}
    if pair["adjudicated"] is not None and len(raters) >= 2:
        return "adjudicated"
    return "rated" if raters else "unrated"


def evidence_level(dataset: Dataset, split: str) -> tuple[str, str]:
    """Classify how much the numbers can be trusted, with an explanation.

    Uses the *derived* status of every document (a claimed status is capped by
    the number of independent annotators) and the status of every pair.
    """
    resumes, jobs = dataset.split_ids(split)
    keys = [("resumes", i) for i in resumes] + [("jobs", i) for i in jobs]
    statuses = Counter(dataset.statuses.get(k, "draft") for k in keys)
    pairs = Counter(pair_status(p) for p in dataset.split_pairs(split))
    if dataset.is_illustrative or statuses.get("illustrative"):
        return "illustrative", ("ILLUSTRATIVE DATA: these annotations only demonstrate the format. "
                                "The numbers below are NOT accuracy measurements.")
    documents_done = statuses.get("adjudicated", 0) == len(keys)
    pairs_done = pairs.get("adjudicated", 0) == sum(pairs.values())
    if documents_done and pairs_done:
        return "adjudicated", "All annotations and pair ratings in this split are adjudicated."
    gaps = [f"{n} {s} document(s)" for s, n in sorted(statuses.items()) if s != "adjudicated"]
    gaps += [f"{n} {s} pair(s)" for s, n in sorted(pairs.items()) if s != "adjudicated"]
    return "preliminary", ("PRELIMINARY: not everything is adjudicated (" + ", ".join(gaps)
                           + "). Treat the numbers as indicative only.")


def _in_split(dataset: Dataset, split: str, key: tuple[str, str]) -> bool:
    resumes, jobs = dataset.split_ids(split)
    return key[1] in (resumes if key[0] == "resumes" else jobs)


def _limitations(dataset: Dataset, split: str) -> list[str]:
    notes: list[str] = []
    developers = [p["id"] for p in dataset.manifest.get("people", []) if p.get("is_developer")]
    if developers:
        notes.append(f"Annotators/adjudicators who also develop the rules: {', '.join(developers)}.")
    authored = sum(1 for k, meta in dataset.meta.items()
                   if meta.get("author_role") == "developer" and _in_split(dataset, split, k))
    if authored:
        notes.append(f"{authored} document(s) written by the rule developer.")
    resets = freeze_resets(dataset)
    if resets:
        notes.append(f"The frozen test split has been reset {resets} time(s); see audit.jsonl for the reasons.")
    excluded = [f"{k[0]}/{k[1]} ({why})" for k, why in sorted(dataset.excluded.items())
                if _in_split(dataset, split, k)]
    if excluded:
        notes.append("Excluded from accuracy metrics: " + ", ".join(excluded) + ".")
    drifted = sorted(f"{f}/{i}" for f, i in dataset.drift if _in_split(dataset, split, (f, i)))
    if drifted:
        notes.append(f"Evaluated on snapshot text: the current extractor gives different text for {', '.join(drifted)}, "
                     "so these results do not reflect the current PDF/OCR extraction.")
    keys = [k for k in dataset.documents if _in_split(dataset, split, k)]
    unpinned = sum(1 for k in keys if k not in dataset.snapshotted)
    if unpinned and not dataset.is_illustrative:
        notes.append(f"{unpinned} of {len(keys)} document(s) have no text snapshot; their input is the live extraction.")
    assignments = sum(1 for e in audit.read(dataset.root / audit.AUDIT_FILE) if e.get("action") == "assign_splits")
    if assignments > 1:
        notes.append(f"The dev/test split was assigned {assignments} times (see audit.jsonl for the reasons).")
    if dataset.manifest["guidelines_version"] != "1.0":
        pending = decisions.pending()
        if pending:
            notes.append(f"Guidelines {dataset.manifest['guidelines_version']} apply provisional rules awaiting project-owner approval ({', '.join(pending)}; "
                         "see eval/DECISIONS.md).")
    return notes


def freeze_resets(dataset: Dataset) -> int:
    """Number of recorded resets of the frozen test split."""
    return sum(1 for e in audit.read(dataset.root / audit.AUDIT_FILE) if e.get("action") == audit.RESET)


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=PROJECT_ROOT, capture_output=True, text=True,
                             timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def _git_commit() -> str | None:
    return _git("rev-parse", "HEAD") or None


def git_dirty() -> bool | None:
    """True when tracked files differ from HEAD (untracked files are not counted)."""
    status = _git("status", "--porcelain", "--untracked-files=no")
    return None if status is None else bool(status)


def _rounded(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(value, digits)


def _ci(items: list[Any], statistic: Any) -> list[float] | None:
    interval = m.bootstrap_ci(items, statistic, resamples=BOOTSTRAP_RESAMPLES, seed=BOOTSTRAP_SEED)
    return None if interval is None else [round(interval[0], 4), round(interval[1], 4)]


def _prf_dict(prf: m.PRF) -> dict[str, Any]:
    return {k: _rounded(v) if isinstance(v, float) else v for k, v in prf.as_dict().items()}


def _by_category(rows: Iterable[tuple[str, m.PRF]]) -> dict[str, dict[str, Any]]:
    """Pool PRF counts per category; suppress metric values below MIN_CATEGORY_SUPPORT."""
    pooled: dict[str, list[m.PRF]] = {}
    for category, prf in rows:
        pooled.setdefault(category, []).append(prf)
    out: dict[str, dict[str, Any]] = {}
    for category in sorted(pooled):
        prf = m.micro_prf(pooled[category])
        support = prf.tp + prf.fn
        enough = support >= MIN_CATEGORY_SUPPORT
        out[category] = {"support": support, "tp": prf.tp, "fp": prf.fp, "fn": prf.fn,
                         "precision": _rounded(prf.precision) if enough else None,
                         "recall": _rounded(prf.recall) if enough else None,
                         "f1": _rounded(prf.f1) if enough else None, "sufficient_sample": enough}
    return out


def _category_rows(predicted: set[str], gold: set[str],
                   category: Callable[[str], str]) -> list[tuple[str, m.PRF]]:
    rows = []
    for cat in sorted({category(s) for s in predicted | gold}):
        rows.append((cat, m.set_prf({s for s in predicted if category(s) == cat},
                                    {s for s in gold if category(s) == cat})))
    return rows


def _coverage(in_vocabulary: int, total: int) -> float | None:
    return in_vocabulary / total if total else None


# --------------------------------------------------------------------------- #
# Evaluation
# --------------------------------------------------------------------------- #
def evaluate(dataset: Dataset, split: str = "dev", allow_test: bool = False, *, purpose: str | None = None,
             authorized_by: str | None = None, run_log: Path | None = None) -> dict[str, Any]:
    """Evaluate one split and return a JSON-serialisable metrics document.

    A held-out test evaluation needs ``allow_test=True`` (a guard against
    evaluating the test split by mistake; it grants nothing) and, for a
    non-illustrative dataset, passes the test-run policy in :mod:`heldout`:
    a ``purpose``, an ``authorized_by`` test authorizer and budget left for the
    current freeze. Every permitted test run is recorded in the dataset's
    ``audit.jsonl`` before the result is returned, whoever the caller is (the CLI
    or Python code). ``run_log`` is the reports folder's ``runs.jsonl`` that the
    caller will write the run to (the CLI passes it; Python callers may omit it).
    The recorded authorization is returned in ``meta["held_out_run"]``.
    """
    held_out: dict[str, Any] | None = None
    if split == "test":
        if not allow_test:
            raise EvaluationRefused("The test split is held out. Pass allow_test=True (CLI: "
                                    "--use-test-split) only for a final, pre-registered run.")
        if not dataset.manifest["splits"]["test"].get("frozen"):
            raise EvaluationRefused("Freeze the test split first (scripts/evaluate.py freeze-test).")
        if test_split_checksum(dataset) != dataset.manifest["splits"]["test"].get("sha256"):
            raise EvaluationRefused("The frozen test split has been modified.")
        try:
            held_out = heldout.authorize(dataset, purpose, authorized_by, run_log)
        except PermissionError as exc:
            raise EvaluationRefused(str(exc)) from None

    resume_ids, job_ids = dataset.split_ids(split)
    # Date-independent components (skills); date-dependent ones are always built
    # with a document's reference date below.
    analyzer = ResumeAnalyzer(DEFAULT_CONFIG)
    vocabulary = skill_vocabulary()
    db_names = vocabulary.names

    def category(skill: str) -> str:
        return vocabulary.categories.get(skill, "Not in database")

    def text_of(folder: str, item_id: str) -> str:
        key = (folder, item_id)
        if key not in dataset.texts:
            dataset.texts[key] = extract_text(dataset.root, folder, dataset.documents[key])
        return dataset.texts[key]

    def family(folder: str, item_id: str) -> str:
        return str((dataset.meta.get((folder, item_id), {}).get("metadata") or {}).get("job_family", "unspecified"))

    errors: dict[str, list[dict[str, Any]]] = {"resume_skills": [], "job_skills": [],
                                               "education": [], "experience": []}

    # ---------------------------------------------------------------- resumes
    skill_prf: list[m.PRF] = []
    skill_categories: list[tuple[str, m.PRF]] = []
    skill_families: list[tuple[str, m.PRF]] = []
    context_fp = 0
    gold_total = gold_in_db = 0
    edu_level: list[tuple[str | None, str | None]] = []
    edu_pursuing: list[tuple[frozenset[str], frozenset[str]]] = []
    field_prf: list[m.PRF] = []
    field_total = field_in_vocab = 0
    exp_pairs: list[tuple[float, float]] = []
    stated: list[tuple[float | None, float | None]] = []
    not_in_db: Counter[str] = Counter()
    evaluated_resumes = [rid for rid in resume_ids if rid in dataset.resumes]
    for rid in evaluated_resumes:
        ann = dataset.resumes[rid]
        text = text_of("resumes", rid)
        as_of = reference_date(ann)

        predicted = set(analyzer.skill_extractor.extract(text))
        used = used_skills(ann["skills"])
        used_db = used & db_names
        non_used_only = {s["skill"] for s in ann["skills"]} - used
        not_in_db.update(used - db_names)
        gold_total += len(used)
        gold_in_db += len(used_db)
        # Extraction quality is measured against skills the database can express;
        # skills outside it are a coverage gap, not an extraction miss (audit H7).
        prf = m.set_prf(predicted, used_db)
        skill_prf.append(prf)
        skill_categories += _category_rows(predicted, used_db, category)
        skill_families.append((family("resumes", rid), prf))
        context_fp += len(predicted & non_used_only)
        if prf.fp or prf.fn:
            errors["resume_skills"].append({"id": rid, "false_positives": sorted(predicted - used),
                                            "false_negatives": sorted(used_db - predicted),
                                            "context_errors": sorted(predicted & non_used_only)})

        edu = EducationExtractor(DEFAULT_CONFIG.policy, today=as_of).analyze(text, "")
        completed = [e["level"] for e in ann["education"] if e["status"] == "completed"]
        gold_level = max(completed, key=lambda lvl: DEGREE_LEVELS[lvl]) if completed else None
        gold_pursuing = frozenset(e["level"] for e in ann["education"] if e["status"] == "in_progress")
        edu_level.append((edu.highest_level, gold_level))
        edu_pursuing.append((frozenset(edu.pursuing_degrees), gold_pursuing))
        gold_fields = {e["field"] for e in ann["education"] if e.get("field")}
        field_total += len(gold_fields)
        field_in_vocab += len(gold_fields & FIELD_VOCABULARY)
        field_prf.append(m.set_prf(set(edu.resume_fields), gold_fields & FIELD_VOCABULARY))
        if edu.highest_level != gold_level or frozenset(edu.pursuing_degrees) != gold_pursuing:
            errors["education"].append({"id": rid, "predicted_level": edu.highest_level,
                                        "gold_level": gold_level,
                                        "predicted_in_progress": sorted(edu.pursuing_degrees),
                                        "gold_in_progress": sorted(gold_pursuing)})

        exp = ExperienceExtractor(DEFAULT_CONFIG.policy, today=as_of).analyze(text, "")
        if ann["experience_months"] is not None:
            exp_pairs.append((exp.timeline_months, ann["experience_months"]))
            if abs(exp.timeline_months - ann["experience_months"]) > EXPERIENCE_TOLERANCE_MONTHS:
                errors["experience"].append({"id": rid, "predicted_months": exp.timeline_months,
                                             "gold_months": ann["experience_months"],
                                             "detected_ranges": exp.date_ranges})
        if "stated_years" in ann:
            # The application reports 0.0 when no figure is stated; the reference uses null.
            stated.append((exp.stated_years or None, ann["stated_years"]))

    # ------------------------------------------------------------------- jobs
    job_prf: list[m.PRF] = []
    job_categories: list[tuple[str, m.PRF]] = []
    job_gold_total = job_gold_in_db = 0
    importance: list[tuple[str, str]] = []
    negated_leaks = 0
    req_level: list[tuple[str | None, str | None]] = []
    pref_levels: list[tuple[frozenset[str], frozenset[str]]] = []
    no_degree: list[tuple[bool, bool]] = []
    related: list[tuple[bool, bool]] = []
    job_field_prf: list[m.PRF] = []
    job_field_total = job_field_in_vocab = 0
    min_years: list[tuple[float | None, float | None]] = []
    evaluated_jobs = [jid for jid in job_ids if jid in dataset.jobs]
    for jid in evaluated_jobs:
        ann = dataset.jobs[jid]
        text = text_of("jobs", jid)
        predicted_jobs = analyzer.skill_extractor.extract_job_skills(text)
        gold_imp = aggregate_job_importance(ann["skills"])  # order-independent (audit H1)
        gold = {k for k, v in gold_imp.items() if v != "negated"}
        gold_db = gold & db_names
        negated = {k for k, v in gold_imp.items() if v == "negated"}
        job_gold_total += len(gold)
        job_gold_in_db += len(gold_db)
        prf = m.set_prf(set(predicted_jobs), gold_db)
        job_prf.append(prf)
        job_categories += _category_rows(set(predicted_jobs), gold_db, category)
        negated_leaks += len(set(predicted_jobs) & negated)
        for name in set(predicted_jobs) & gold:
            importance.append(("required" if predicted_jobs[name].required else "preferred", gold_imp[name]))
        if prf.fp or prf.fn:
            errors["job_skills"].append({"id": jid, "false_positives": sorted(set(predicted_jobs) - gold),
                                         "false_negatives": sorted(gold_db - set(predicted_jobs)),
                                         "negated_but_extracted": sorted(set(predicted_jobs) & negated)})
        job_as_of = reference_date(ann)
        edu = EducationExtractor(DEFAULT_CONFIG.policy, today=job_as_of).analyze("", text)
        requirement = ann["education_requirement"]
        levels = requirement["required_levels"]
        gold_req = min(levels, key=lambda lvl: DEGREE_LEVELS[lvl]) if levels else None
        req_level.append((edu.required_level, gold_req))
        pref_levels.append((frozenset(edu.preferred_degrees), frozenset(requirement["preferred_levels"])))
        no_degree.append((edu.no_degree_required, requirement["no_degree_required"]))
        if "related_field_accepted" in requirement:
            related.append((edu.accepts_related_field, requirement["related_field_accepted"]))
        gold_fields = set(requirement["fields"])
        job_field_total += len(gold_fields)
        job_field_in_vocab += len(gold_fields & FIELD_VOCABULARY)
        job_field_prf.append(m.set_prf(set(edu.job_fields), gold_fields & FIELD_VOCABULARY))
        min_years.append((ExperienceExtractor(DEFAULT_CONFIG.policy, today=job_as_of).required_years(text),
                          ann["min_years"]))

    # ------------------------------------------------------------------ pairs
    split_pairs = dataset.split_pairs(split)
    rated: list[dict[str, Any]] = []
    for pair in (p for p in split_pairs if pair_status(p) == "adjudicated"):
        resume = ParsedDocument(text_of("resumes", pair["resume_id"]), pair["resume_id"], "eval")
        job = ParsedDocument(text_of("jobs", pair["job_id"]), pair["job_id"], "eval")
        # The resume's reference date: "present" roles and in-progress degrees
        # are judged as of the document's date.
        as_of = dataset.reference_date("resumes", pair["resume_id"])
        result = analyzer_as_of(as_of).analyze(resume, job)
        outcome = pair.get("adjudication")
        rated.append({"resume_id": pair["resume_id"], "job_id": pair["job_id"],
                      "reference_date": as_of.isoformat(),
                      "ats": result.ats.overall, "similarity": round(result.similarity.score, 4),
                      "components": {key: round(result.ats.component(key).score, 4)
                                     for key in ("skills", "education", "experience")},
                      "adjudicated": pair["adjudicated"],
                      "adjudicated_alignment": {key: outcome[f"{key}_alignment"]
                                                for key in ("skill", "education", "experience")}
                      if outcome else None,
                      "job_family": family("jobs", pair["job_id"])})
    ats = [r["ats"] for r in rated]
    sims = [r["similarity"] for r in rated]
    gold_r = [float(r["adjudicated"]) for r in rated]
    ndcgs, pair_correct, pair_total, ties = [], 0.0, 0, 0
    for jid in sorted({r["job_id"] for r in rated}):
        group = [r for r in rated if r["job_id"] == jid]
        ties += len(group) - len({g["ats"] for g in group})
        if len(group) >= 2:
            score = m.ndcg_at_k([g["ats"] for g in group], [g["adjudicated"] for g in group], NDCG_K)
            if score is not None:
                ndcgs.append(score)
            acc, n = m.pairwise_accuracy([g["ats"] for g in group], [g["adjudicated"] for g in group])
            if acc is not None:
                pair_correct += acc * n
                pair_total += n
    rater_scores: dict[str, dict[str, int]] = {}
    for pair in split_pairs:
        for rating in pair["ratings"]:
            rater_scores.setdefault(rating["rater"], {})[f"{pair['resume_id']}|{pair['job_id']}"] = rating["score"]
    kappa, kappa_pairs = m.mean_pairwise_kappa(rater_scores)
    spearman_ci = m.crossed_bootstrap_ci(
        rated, lambda r: r["resume_id"], lambda r: r["job_id"],
        lambda rows: m.spearman([r["ats"] for r in rows], [float(r["adjudicated"]) for r in rows]),
        resamples=BOOTSTRAP_RESAMPLES, seed=BOOTSTRAP_SEED, min_rows=MIN_CLUSTERS[0], min_cols=MIN_CLUSTERS[1])

    components: dict[str, Any] = {}
    for key, gold_key in (("skills", "skill"), ("education", "education"), ("experience", "experience")):
        points = [(r["components"][key], float(r["adjudicated_alignment"][gold_key])) for r in rated
                  if r["adjudicated_alignment"] and r["adjudicated_alignment"][gold_key] is not None]
        enough = len(points) >= MIN_COMPONENT_PAIRS
        components[key] = {"n": len(points), "sufficient_sample": enough,
                           "spearman": _rounded(m.spearman([p for p, _ in points], [g for _, g in points]))
                           if enough else None}
    families: dict[str, dict[str, Any]] = {}
    for fam in sorted({r["job_family"] for r in rated}):
        group = [r for r in rated if r["job_family"] == fam]
        enough = len(group) >= MIN_COMPONENT_PAIRS
        families[fam] = {"n_pairs": len(group), "sufficient_sample": enough,
                         "spearman_ats_vs_rating": _rounded(m.spearman(
                             [g["ats"] for g in group], [float(g["adjudicated"]) for g in group]))
                         if enough else None}

    level, banner = evidence_level(dataset, split)
    micro = m.micro_prf(skill_prf)
    job_micro = m.micro_prf(job_prf)
    pair_counts = Counter(pair_status(p) for p in split_pairs)
    metrics: dict[str, Any] = {
        "meta": {
            "dataset": dataset.manifest["name"], "dataset_version": dataset.manifest["version"],
            "schema_version": dataset.schema_version,
            "provenance": dataset.manifest["provenance"], "split": split,
            "evidence_level": level, "banner": banner, "limitations": _limitations(dataset, split),
            "guidelines_version": dataset.manifest["guidelines_version"],
            "commit": _git_commit(), "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "counts": {"resumes": len(resume_ids), "jobs": len(job_ids), "rated_pairs": len(rated),
                       "resumes_evaluated": len(evaluated_resumes), "jobs_evaluated": len(evaluated_jobs),
                       "pairs_in_split": len(split_pairs),
                       "pairs_by_status": dict(sorted(pair_counts.items()))},
            "test_freeze_resets": freeze_resets(dataset),
            "excluded": {f"{k[0]}/{k[1]}": why for k, why in sorted(dataset.excluded.items())
                         if _in_split(dataset, split, k)},
            "config": evaluation_config(allow_test),
            "text": {"source": dataset.text_source,
                     "documents": len([k for k in dataset.documents if _in_split(dataset, split, k)]),
                     "from_snapshot": len([k for k in dataset.snapshotted if _in_split(dataset, split, k)]),
                     "extraction_drift": sorted(f"{f}/{i}" for f, i in dataset.drift
                                                if _in_split(dataset, split, (f, i)))},
        },
        "agreement": agreement.compute(dataset, split),
        "resume_skills": {
            **_prf_dict(micro),
            "scope": "skills in the database (canonical names); out-of-database skills are reported as coverage",
            "macro_f1": _rounded(m.macro_f1(skill_prf)),
            "micro_f1_ci95": _ci(skill_prf, lambda s: m.micro_prf(s).f1),
            "context_false_positives": context_fp,
            "database_coverage": _rounded(_coverage(gold_in_db, gold_total)),
            "gold_skills_total": gold_total, "gold_skills_in_database": gold_in_db,
            "recall_including_out_of_database": _rounded(micro.tp / gold_total) if gold_total else None,
            "gold_skills_not_in_database": dict(not_in_db.most_common()),
            "by_category": _by_category(skill_categories),
            "by_job_family": _by_category(skill_families),
        },
        "job_skills": {
            **_prf_dict(job_micro),
            "scope": "requested (required or preferred) skills in the database",
            "database_coverage": _rounded(_coverage(job_gold_in_db, job_gold_total)),
            "importance_accuracy": _rounded(m.accuracy(importance)),
            "importance_n": len(importance),
            "negated_skills_extracted": negated_leaks,
            "by_category": _by_category(job_categories),
        },
        "education": {
            "highest_completed_level_accuracy": _rounded(m.accuracy(edu_level)), "n": len(edu_level),
            "in_progress_set_accuracy": _rounded(m.accuracy(edu_pursuing)),
            "resume_field": {**_prf_dict(m.micro_prf(field_prf)),
                             "vocabulary_coverage": _rounded(_coverage(field_in_vocab, field_total)),
                             "gold_fields_total": field_total},
            "job_required_level_accuracy": _rounded(m.accuracy(req_level)), "jobs_n": len(req_level),
            "job_preferred_levels_accuracy": _rounded(m.accuracy(pref_levels)),
            "no_degree_required_accuracy": _rounded(m.accuracy(no_degree)),
            "related_field_accepted_accuracy": _rounded(m.accuracy(related)), "related_field_n": len(related),
            "job_field": {**_prf_dict(m.micro_prf(job_field_prf)),
                          "vocabulary_coverage": _rounded(_coverage(job_field_in_vocab, job_field_total)),
                          "gold_fields_total": job_field_total},
        },
        "experience": {
            "timeline_mae_months": _rounded(m.mean_absolute_error(exp_pairs), 2), "n": len(exp_pairs),
            f"within_{EXPERIENCE_TOLERANCE_MONTHS}_months": _rounded(m.within(exp_pairs, EXPERIENCE_TOLERANCE_MONTHS)),
            "stated_years_accuracy": _rounded(m.accuracy(stated)), "stated_years_n": len(stated),
            "stated_years_mae": _rounded(m.mean_absolute_error(
                [(p, g) for p, g in stated if p is not None and g is not None]), 2),
            "job_min_years_accuracy": _rounded(m.accuracy(min_years)),
        },
        "relevance": {
            "n_pairs": len(rated),
            "spearman_ats_vs_rating": _rounded(m.spearman(ats, gold_r)),
            "spearman_ats_ci95": None if spearman_ci.interval is None
            else [round(spearman_ci.interval[0], 4), round(spearman_ci.interval[1], 4)],
            "spearman_ci_method": spearman_ci.method,
            "spearman_ci_note": spearman_ci.note,
            "spearman_similarity_vs_rating": _rounded(m.spearman(sims, gold_r)),
            f"mean_ndcg_at_{NDCG_K}": _rounded(sum(ndcgs) / len(ndcgs)) if ndcgs else None,
            "pairwise_ranking_accuracy": _rounded(pair_correct / pair_total) if pair_total else None,
            "pairwise_comparisons": pair_total,
            "ats_ties_within_jobs": ties,
            "inter_rater_quadratic_kappa": _rounded(kappa), "rater_pairs": kappa_pairs,
            "components_vs_alignment": components,
            "by_job_family": families,
            "scores": rated,
        },
        "errors": errors,
        # supplementary metadata (D16): computed beside the metrics, never from or into them
        "duration_coverage": durations.coverage(dataset, split),
    }
    if held_out is not None:
        # Recorded only once the evaluation has succeeded: a run that crashed showed no numbers.
        metrics["meta"]["held_out_run"] = heldout.record(dataset, held_out, run_log)
    return metrics
