"""Downloadable Markdown and JSON reports for an analysis."""

from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # avoid a circular import at runtime
    from src.pipeline import AnalysisResult


def _bullets(items: list[str], empty: str = "_None_") -> str:
    """Render a Markdown bullet list."""
    return "\n".join(f"- {item}" for item in items) if items else empty


def build_markdown_report(result: "AnalysisResult") -> str:
    """Render a human-readable improvement report in Markdown.

    Args:
        result: A completed :class:`~src.pipeline.AnalysisResult`.

    Returns:
        The report as a Markdown string.
    """
    ats = result.ats
    rows = "\n".join(
        f"| {c.label} | {c.percentage:.1f}% | {c.weight:.0%} | {c.contribution:.1f} / {c.max_contribution:.0f} |"
        for c in ats.components
    )
    explanations = "\n".join(
        f"**{c.label}**\n{_bullets(list(c.explanation))}\n" for c in ats.components
    )
    recs = "\n".join(
        f"{i}. **[{r.priority.label}] {r.title}** ({r.area})  \n   {r.detail}  \n   _Why: {r.trigger}_"
        for i, r in enumerate(result.recommendations.recommendations, start=1)
    ) or "_No recommendations: great job!_"
    edu, exp = result.education, result.experience
    required_years = f"{exp.required_years:g}+" if exp.required_years else "not stated"

    return f"""# ResumeGuardian AI: ATS Analysis Report

_Generated {datetime.now():%Y-%m-%d %H:%M}_ · Resume: `{result.resume.source_name}` · Job: `{result.job.source_name}`

## Overall ATS Score: {ats.overall:.1f} / 100 ({ats.band})

| Component | Score | Weight | Points |
| --- | --- | --- | --- |
{rows}
| **Total** | | **100%** | **{ats.overall:.1f} / 100** |

### How each score was calculated
{explanations}
## Skills
- **Matched ({len(result.skills.matched)}):** {', '.join(result.skills.matched) or 'none'}
- **Missing required ({len(result.skills.missing_required)}):** {', '.join(result.skills.missing_required) or 'none'}
- **Missing preferred ({len(result.skills.missing_preferred)}):** {', '.join(result.skills.missing_preferred) or 'none'}
- **Additional ({len(result.skills.additional)}):** {', '.join(result.skills.additional) or 'none'}

## Education
- Highest completed degree: {edu.highest_level or 'not detected'} ({', '.join(edu.resume_fields) or 'field not detected'})
- In progress: {', '.join(edu.pursuing_degrees) or 'none'}
- Required: {edu.required_level or ('no degree required' if edu.no_degree_required else 'not stated')} ({', '.join(edu.job_fields) or 'any field'})
- Preferred: {', '.join(edu.preferred_degrees) or 'none'}

## Experience
- Estimated experience: {exp.resume_years:g} years · Required: {required_years}
- Dated roles detected: {', '.join(exp.date_ranges) or 'none'}

## Strengths
{_bullets(result.recommendations.strengths)}

## Recommendations
{recs}

---
_ResumeGuardian AI runs entirely locally. Scores are heuristic guidance, not a hiring decision._
"""


def build_json_report(result: "AnalysisResult") -> str:
    """Serialise the analysis as pretty-printed JSON."""
    return json.dumps(result.to_dict(), indent=2, default=str)


def build_report(result: "AnalysisResult") -> str:
    """Backward-compatible alias for :func:`build_markdown_report`."""
    return build_markdown_report(result)
