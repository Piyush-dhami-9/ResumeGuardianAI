"""Render a metrics document as a human-readable Markdown report."""

from __future__ import annotations

from typing import Any


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.3f}"
    if isinstance(value, list) and len(value) == 2 and all(isinstance(v, float) for v in value):
        return f"[{value[0]:.3f}, {value[1]:.3f}]"
    return str(value)


def _table(rows: list[tuple[str, Any]]) -> str:
    return "| Metric | Value |\n| --- | --- |\n" + "\n".join(f"| {k} | {_fmt(v)} |" for k, v in rows)


def _category_table(categories: dict[str, dict[str, Any]], label: str) -> list[str]:
    if not categories:
        return []
    lines = ["", f"{label} (metrics shown only with reference support ≥ 10; otherwise n/a):", "",
             "| Category | Support | TP / FP / FN | Precision | Recall | F1 |", "| --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {name} | {c['support']} | {c['tp']} / {c['fp']} / {c['fn']} | {_fmt(c['precision'])} | "
              f"{_fmt(c['recall'])} | {_fmt(c['f1'])} |" for name, c in categories.items()]
    return lines


def _agreement(result: dict[str, Any]) -> list[str]:
    agreement = result.get("agreement")
    if not agreement:
        return []
    lines = ["", "## Inter-annotator agreement", "",
             "Between independent annotators, before adjudication. This measures how consistently the guidelines "
             "are applied, not accuracy.", ""]
    lines += [f"- {note}" for note in agreement.get("notes", [])]
    resumes, jobs, ratings = agreement.get("resumes"), agreement.get("jobs"), agreement.get("ratings") or {}
    for pair, a in ((resumes or {}).get("by_annotator_pair") or {}).items():
        sk, ed, ex = a["skills"], a["education"], a["experience"]
        ctx, lvl, months = sk["context_on_matched_mentions"], ed["highest_completed_level"], ex["experience_months"]
        ba = months.get("bland_altman") or {}
        lines += ["", f"### Resumes: {pair} ({a['documents']} documents)", "", _table([
            ("Used-skill set F1", sk["used_skill_set"]["f1"]),
            ("Used-skill set F1 95% CI", sk["used_skill_set"]["f1_ci95"]),
            ("Skill set F1, in database / outside", f"{_fmt(sk['used_skill_set_in_database']['f1'])} / "
                                                   f"{_fmt(sk['used_skill_set_outside_database']['f1'])}"),
            ("Mention F1, exact span / ≥ 50% overlap", f"{_fmt(sk['mentions_exact_span']['f1'])} / "
                                                      f"{_fmt(sk['mentions_overlapping_span']['f1'])}"),
            ("Context agreement on matched mentions (n)", f"{_fmt(ctx['raw_agreement'])} ({ctx['n']})"),
            ("Context κ / α (nominal)", f"{_fmt(ctx['cohen_kappa'])} / {_fmt(ctx['krippendorff_alpha'])}"),
            ("Highest completed level agreement (n)", f"{_fmt(lvl['raw_agreement'])} ({lvl['n']})"),
            ("Highest level κ / α", f"{_fmt(lvl['cohen_kappa'])} / {_fmt(lvl['krippendorff_alpha'])}"),
            ("Experience months within ±3 / ±6 (n)", f"{_fmt(months['within_3'])} / {_fmt(months['within_6'])} "
                                                     f"({months['n']})"),
            ("Experience Bland–Altman mean difference [95% limits]",
             f"{_fmt(ba.get('mean_difference'))} {_fmt(ba.get('limits_of_agreement'))}" if ba else None),
            ("Experience α (interval)", months["krippendorff_alpha"]),
        ])]
    for pair, a in ((jobs or {}).get("by_annotator_pair") or {}).items():
        imp = a["importance_on_shared_skills"]
        lines += ["", f"### Jobs: {pair} ({a['documents']} documents)", "", _table([
            ("Skill set F1", a["skill_set"]["f1"]),
            ("Importance agreement on shared skills (n)", f"{_fmt(imp['raw_agreement'])} ({imp['n']})"),
            ("Importance κ / α (nominal)", f"{_fmt(imp['cohen_kappa'])} / {_fmt(imp['krippendorff_alpha'])}"),
            ("Minimum years exactly equal (n)", f"{_fmt(a['min_years']['exact_agreement'])} ({a['min_years']['n']})"),
            ("Required degree levels exactly equal", a["required_levels"]["exact_agreement"]),
        ])]
    if ratings:
        lines += ["", "### Pair ratings", "", _table([
            ("Rated pairs (≥ 2 raters)", ratings.get("pairs")),
            ("Krippendorff α (ordinal)", ratings.get("krippendorff_alpha_ordinal")),
            ("α 95% CI (crossed bootstrap)", ratings.get("ci95")),
            ("Exact / within-1 agreement", f"{_fmt(ratings.get('exact_agreement'))} / {_fmt(ratings.get('within_1'))}"),
            ("Rating histogram", ", ".join(f"{k}: {v}" for k, v in (ratings.get("histogram") or {}).items()) or None),
        ])]
        if ratings.get("note"):
            lines += ["", f"α {ratings['note']}."]
    return lines


def _duration_coverage(result: dict[str, Any]) -> list[str]:
    """The supplementary duration-coverage section (D16); it has no bearing on any figure above."""
    coverage = result.get("duration_coverage")
    if not coverage:
        return []

    def row(label: str, c: dict[str, Any]) -> str:
        percent = "n/a" if c["coverage_percent"] is None else f"{c['coverage_percent']:.2f} %"
        return (f"| {label} | {c['eligible']} | {c['recorded']} | {c['missing']} | {c['omitted']} | "
                f"{c['explicit_null']} | {percent} |")

    lines = ["", "## Duration coverage (supplementary metadata)", "", f"> {coverage['note']}", "",
             "| Records | Eligible | Recorded | Missing | Omitted | Explicit null | Coverage |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for key, label in (("individual_annotations", "Individual annotations"), ("pair_ratings", "Pair ratings"),
                       ("adjudications", "Adjudications")):
        lines.append(row(f"**{label}**", coverage[key]))
        lines += [row(f"{label}, guidelines {version}", c)
                  for version, c in coverage[key]["by_guidelines_version"].items()]
    lines += ["", "Missing = omitted + explicit null; nothing is filled in. Coverage = recorded / eligible. "
                  "Eligible records are the valid records loaded for this split."]
    return lines


def render_markdown(result: dict[str, Any]) -> str:
    """Build the Markdown report for one evaluation run."""
    meta, rs, js = result["meta"], result["resume_skills"], result["job_skills"]
    edu, exp, rel = result["education"], result["experience"], result["relevance"]
    counts = meta["counts"]
    small = counts["resumes"] < 30 or counts["rated_pairs"] < 50
    run = meta.get("run") or {}
    lines = [
        f"# Evaluation report: {meta['dataset']} v{meta['dataset_version']} ({meta['split']} split)",
        "",
        f"> **{meta['banner']}**",
        "",
    ]
    if meta["split"] == "test":
        number = f" #{run['test_run_number']}" if run.get("test_run_number") else ""
        purpose = f": {run['purpose']}" if run.get("purpose") else ""
        lines += [f"> **HELD-OUT TEST RUN{number}{purpose}.** Do not tune anything on these numbers.", ""]
        if run.get("budget_for_freeze"):
            lines += [f"> Run {run['run_in_freeze']} of {run['budget_for_freeze']} allowed for this freeze "
                      f"({run['grants_for_freeze']} extra grant(s)), authorized by `{run['authorized_by']}`.", ""]
    lines += [
        f"- Provenance: `{meta['provenance']}` · evidence level: `{meta['evidence_level']}` · "
        f"schema {meta.get('schema_version', '1.0')} · guidelines v{meta['guidelines_version']}",
        f"- Commit: `{meta['commit'] or 'unknown'}`"
        + (" (uncommitted changes present)" if run.get("code_dirty") else "")
        + f" · generated {meta['generated_at']}",
        f"- Documents: {counts['resumes']} resumes ({counts.get('resumes_evaluated', counts['resumes'])} with a "
        f"reference), {counts['jobs']} jobs ({counts.get('jobs_evaluated', counts['jobs'])} with a reference), "
        f"{counts['rated_pairs']} adjudicated pairs of {counts.get('pairs_in_split', counts['rated_pairs'])}",
    ]
    if counts.get("pairs_by_status"):
        lines.append("- Pairs by status: " + ", ".join(f"{k} {v}" for k, v in counts["pairs_by_status"].items()))
    if run.get("dataset_checksum"):
        lines.append(f"- Dataset checksum: `{run['dataset_checksum']}`")
    text = meta.get("text")
    if text:
        drift = text.get("extraction_drift") or []
        lines.append(f"- Evaluation text: `{text['source']}` · {text['from_snapshot']} of {text['documents']} documents "
                     "from verified snapshots" + (f" · **extraction drift: {', '.join(drift)}**" if drift else ""))
    if small:
        lines.append("- **Small sample:** intervals are wide; do not compare runs on point estimates alone.")
    lines += [f"- Limitation: {note}" for note in meta.get("limitations", [])]
    lines += [
        "", "## Resume skills", "",
        "Extraction is measured against skills the database contains (gold = mentions annotated `used`). "
        "Skills outside the database are a coverage gap, reported separately.", "",
        _table([("Precision", rs["precision"]), ("Recall (skills in the database)", rs["recall"]),
                ("Micro F1", rs["f1"]), ("Micro F1 95% CI (bootstrap over resumes)", rs["micro_f1_ci95"]),
                ("Macro F1", rs["macro_f1"]), ("TP / FP / FN", f"{rs['tp']} / {rs['fp']} / {rs['fn']}"),
                ("Database coverage of gold skills", rs.get("database_coverage")),
                ("Recall including out-of-database skills", rs.get("recall_including_out_of_database")),
                ("Extracted skills annotated only as negated/aspirational/incidental", rs["context_false_positives"])]),
        "", "Gold skills missing from `skills_database.csv`: "
        + (", ".join(f"{k} ({v})" for k, v in rs["gold_skills_not_in_database"].items()) or "none"),
    ]
    lines += _category_table(rs.get("by_category", {}), "By skill category")
    lines += _category_table(rs.get("by_job_family", {}), "By resume job family")
    lines += [
        "", "## Job skills", "",
        _table([("Precision", js["precision"]), ("Recall (skills in the database)", js["recall"]), ("F1", js["f1"]),
                ("Database coverage of requested skills", js.get("database_coverage")),
                ("Required/preferred accuracy (on matched skills)", js["importance_accuracy"]),
                ("Matched skills compared", js["importance_n"]),
                ("Negated skills wrongly extracted", js["negated_skills_extracted"])]),
    ]
    lines += _category_table(js.get("by_category", {}), "By skill category")
    resume_field, job_field = edu.get("resume_field", {}), edu.get("job_field", {})
    lines += [
        "", "## Education", "",
        _table([("Highest completed level accuracy", edu["highest_completed_level_accuracy"]),
                ("In-progress degrees exactly right", edu["in_progress_set_accuracy"]),
                ("Resume field of study F1 (fields in the app vocabulary)", resume_field.get("f1")),
                ("Resume fields in the app vocabulary", resume_field.get("vocabulary_coverage")),
                ("Job required-level accuracy", edu["job_required_level_accuracy"]),
                ("Job preferred-levels accuracy", edu.get("job_preferred_levels_accuracy")),
                ("Job 'no degree required' accuracy", edu["no_degree_required_accuracy"]),
                ("Job 'related field accepted' accuracy", edu.get("related_field_accepted_accuracy")),
                ("Job field of study F1", job_field.get("f1"))]),
        "", "## Experience", "",
        _table([("Timeline MAE (months)", exp["timeline_mae_months"]),
                ("Within ±6 months", exp["within_6_months"]), ("Resumes with gold months", exp["n"]),
                ("Stated years exactly right", exp.get("stated_years_accuracy")),
                ("Stated years MAE (both stated)", exp.get("stated_years_mae")),
                ("Job minimum-years accuracy", exp["job_min_years_accuracy"])]),
        "", "## Relevance (ATS vs. adjudicated human rating, 0–4)", "",
        _table([("Spearman ρ (ATS)", rel["spearman_ats_vs_rating"]),
                ("Spearman ρ 95% CI", rel["spearman_ats_ci95"]),
                ("Spearman ρ (similarity only)", rel["spearman_similarity_vs_rating"]),
                ("Mean NDCG@5 per job", rel["mean_ndcg_at_5"]),
                ("Pairwise ranking accuracy", rel["pairwise_ranking_accuracy"]),
                ("Pairwise comparisons", rel["pairwise_comparisons"]),
                ("Tied ATS scores within a job", rel.get("ats_ties_within_jobs")),
                ("Inter-rater agreement (quadratic κ)", rel["inter_rater_quadratic_kappa"])]),
    ]
    if rel.get("spearman_ci_method"):
        lines += ["", f"Interval: {rel['spearman_ci_method']}. {rel['spearman_ci_note']}."]
    components = rel.get("components_vs_alignment") or {}
    if components:
        lines += ["", "ATS components vs. adjudicated alignment ratings (Spearman; needs ≥ 10 pairs):", "",
                  "| Component | Pairs | Spearman ρ |", "| --- | --- | --- |"]
        lines += [f"| {k} | {v['n']} | {_fmt(v['spearman'])} |" for k, v in components.items()]
    lines += _agreement(result)
    lines += _duration_coverage(result)
    lines += ["", "## Error analysis", ""]
    for category, items in result["errors"].items():
        lines.append(f"### {category.replace('_', ' ').title()} ({len(items)})")
        lines += [f"- `{item['id']}`: " + "; ".join(f"{k}={v}" for k, v in item.items() if k != "id")
                  for item in items] or ["- none"]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
