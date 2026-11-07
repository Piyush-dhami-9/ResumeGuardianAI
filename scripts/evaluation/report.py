"""Render a metrics document as a human-readable Markdown report."""

from __future__ import annotations

from typing import Any


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.3f}"
    if isinstance(value, list) and len(value) == 2 and all(isinstance(v, float) for v in value):
        return f"[{value[0]:.3f}, {value[1]:.3f}]"
    return str(value)


def _table(rows: list[tuple[str, Any]]) -> str:
    return "| Metric | Value |\n| --- | --- |\n" + "\n".join(f"| {k} | {_fmt(v)} |" for k, v in rows)


def render_markdown(result: dict[str, Any]) -> str:
    """Build the Markdown report for one evaluation run."""
    meta, rs, js = result["meta"], result["resume_skills"], result["job_skills"]
    edu, exp, rel = result["education"], result["experience"], result["relevance"]
    counts = meta["counts"]
    small = counts["resumes"] < 30 or counts["rated_pairs"] < 50
    lines = [
        f"# Evaluation report: {meta['dataset']} v{meta['dataset_version']} ({meta['split']} split)",
        "",
        f"> **{meta['banner']}**",
        "",
        f"- Provenance: `{meta['provenance']}` · evidence level: `{meta['evidence_level']}` · "
        f"guidelines v{meta['guidelines_version']}",
        f"- Commit: `{meta['commit'] or 'unknown'}` · generated {meta['generated_at']}",
        f"- Documents: {counts['resumes']} resumes, {counts['jobs']} jobs, {counts['rated_pairs']} adjudicated pairs",
    ]
    if small:
        lines.append("- **Small sample:** intervals are wide; do not compare runs on point estimates alone.")
    lines += [
        "", "## Resume skills (gold = mentions annotated as `used`)", "",
        _table([("Precision", rs["precision"]), ("Recall", rs["recall"]), ("Micro F1", rs["f1"]),
                ("Micro F1 95% CI (bootstrap)", rs["micro_f1_ci95"]), ("Macro F1", rs["macro_f1"]),
                ("TP / FP / FN", f"{rs['tp']} / {rs['fp']} / {rs['fn']}"),
                ("Extracted skills annotated only as negated/aspirational/incidental", rs["context_false_positives"])]),
        "", "Gold skills missing from `skills_database.csv`: "
        + (", ".join(f"{k} ({v})" for k, v in rs["gold_skills_not_in_database"].items()) or "none"),
        "", "## Job skills", "",
        _table([("Precision", js["precision"]), ("Recall", js["recall"]), ("F1", js["f1"]),
                ("Required/preferred accuracy (on matched skills)", js["importance_accuracy"]),
                ("Matched skills compared", js["importance_n"]),
                ("Negated skills wrongly extracted", js["negated_skills_extracted"])]),
        "", "## Education", "",
        _table([("Highest completed level accuracy", edu["highest_completed_level_accuracy"]),
                ("In-progress degrees exactly right", edu["in_progress_set_accuracy"]),
                ("Job required-level accuracy", edu["job_required_level_accuracy"]),
                ("Job 'no degree required' accuracy", edu["no_degree_required_accuracy"])]),
        "", "## Experience", "",
        _table([("Timeline MAE (months)", exp["timeline_mae_months"]),
                ("Within ±6 months", exp["within_6_months"]), ("Resumes with gold months", exp["n"]),
                ("Job minimum-years accuracy", exp["job_min_years_accuracy"])]),
        "", "## Relevance (ATS vs. adjudicated human rating, 0–4)", "",
        _table([("Spearman ρ (ATS)", rel["spearman_ats_vs_rating"]),
                ("Spearman ρ 95% CI", rel["spearman_ats_ci95"]),
                ("Spearman ρ (similarity only)", rel["spearman_similarity_vs_rating"]),
                ("Mean NDCG@5 per job", rel["mean_ndcg_at_5"]),
                ("Pairwise ranking accuracy", rel["pairwise_ranking_accuracy"]),
                ("Pairwise comparisons", rel["pairwise_comparisons"]),
                ("Inter-rater agreement (quadratic κ)", rel["inter_rater_quadratic_kappa"])]),
        "", "## Error analysis", "",
    ]
    for category, items in result["errors"].items():
        lines.append(f"### {category.replace('_', ' ').title()} ({len(items)})")
        lines += [f"- `{item['id']}`: " + "; ".join(f"{k}={v}" for k, v in item.items() if k != "id")
                  for item in items] or ["- none"]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
