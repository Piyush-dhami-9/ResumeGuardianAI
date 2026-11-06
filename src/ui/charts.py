"""Plotly figures for the analysis dashboard."""

from __future__ import annotations

import plotly.graph_objects as go

from src.nlp.extractor import SkillAnalysis
from src.nlp.vectorizer import VectorizationResult
from src.scoring.ats_score import ATSResult
from src.ui.theme import BAND_COLORS, MONO_STACK, PALETTE, SANS_STACK

_FONT = dict(family=SANS_STACK.replace("'", ""), color=PALETTE["ink"], size=13)


def _base_layout(fig: go.Figure, height: int) -> go.Figure:
    """Apply shared layout settings."""
    fig.update_layout(
        height=height, margin=dict(l=8, r=16, t=8, b=8), font=_FONT,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title=None, traceorder="normal"),
    )
    return fig


def score_gauge(ats: ATSResult) -> go.Figure:
    """Semi-circular gauge for the overall ATS score."""
    color = BAND_COLORS.get(ats.band, PALETTE["accent"])
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=ats.overall,
        number=dict(suffix="", font=dict(size=54, family=MONO_STACK.replace("'", ""), color=color)),
        gauge=dict(
            axis=dict(range=[0, 100], tickwidth=0, tickcolor=PALETTE["line"],
                      tickvals=[0, 50, 65, 80, 100], tickfont=dict(size=11, color=PALETTE["muted"])),
            bar=dict(color=color, thickness=0.32),
            bgcolor=PALETTE["track"], borderwidth=0,
            threshold=dict(line=dict(color=PALETTE["ink"], width=2), thickness=0.8, value=ats.overall),
        ),
    ))
    return _base_layout(fig, 230).update_layout(margin=dict(l=36, r=40, t=24, b=0))


def component_breakdown(ats: ATSResult) -> go.Figure:
    """Stacked bars: points earned vs. points available for each component."""
    labels = [f"{c.label} ({c.weight:.0%})" for c in ats.components][::-1]
    earned = [c.contribution for c in ats.components][::-1]
    lost = [round(c.max_contribution - c.contribution, 2) for c in ats.components][::-1]
    fig = go.Figure([
        go.Bar(y=labels, x=earned, orientation="h", name="Points earned",
               marker_color=PALETTE["accent"], text=[f"{v:.1f}" for v in earned],
               textposition="inside", insidetextanchor="start",
               hovertemplate="%{y}: %{x:.1f} pts<extra></extra>"),
        go.Bar(y=labels, x=lost, orientation="h", name="Points missed",
               marker_color=PALETTE["track"],
               hovertemplate="%{y}: %{x:.1f} pts missed<extra></extra>"),
    ])
    fig.update_layout(barmode="stack", bargap=0.35)
    fig.update_xaxes(range=[0, 46], title="Points (out of 100 overall)", gridcolor=PALETTE["line"],
                     zeroline=False)
    return _base_layout(fig, 250)


def skills_by_category(skills: SkillAnalysis) -> go.Figure:
    """Matched vs. missing job skills grouped by category."""
    matched = skills.by_category(skills.matched)
    missing = skills.by_category(skills.missing)
    categories = sorted(set(matched) | set(missing),
                        key=lambda c: len(matched.get(c, [])) + len(missing.get(c, [])))
    fig = go.Figure([
        go.Bar(y=categories, x=[len(matched.get(c, [])) for c in categories], orientation="h",
               name="Matched", marker_color=PALETTE["accent"],
               customdata=[", ".join(matched.get(c, [])) for c in categories],
               hovertemplate="%{y}<br>Matched: %{customdata}<extra></extra>"),
        go.Bar(y=categories, x=[len(missing.get(c, [])) for c in categories], orientation="h",
               name="Missing", marker_color=PALETTE["warn"],
               customdata=[", ".join(missing.get(c, [])) for c in categories],
               hovertemplate="%{y}<br>Missing: %{customdata}<extra></extra>"),
    ])
    fig.update_layout(barmode="stack", bargap=0.3)
    fig.update_xaxes(title="Job skills", dtick=1, gridcolor=PALETTE["line"], zeroline=False)
    return _base_layout(fig, max(220, 44 * len(categories) + 70))


def keyword_coverage(vectors: VectorizationResult, n: int = 15) -> go.Figure:
    """Top TF-IDF job terms, coloured by whether the resume contains them."""
    top = vectors.top_terms("job", n)[::-1]
    resume_terms = {t for t, _ in vectors.top_terms("resume", vectors.vocabulary_size)}
    present = [term in resume_terms for term, _ in top]
    fig = go.Figure(go.Bar(
        y=[t for t, _ in top], x=[w for _, w in top], orientation="h",
        marker_color=[PALETTE["accent"] if p else PALETTE["warn"] for p in present],
        customdata=["in resume" if p else "missing from resume" for p in present],
        hovertemplate="%{y}: weight %{x:.3f} (%{customdata})<extra></extra>",
    ))
    fig.update_xaxes(title="TF-IDF weight in job description", gridcolor=PALETTE["line"], zeroline=False)
    return _base_layout(fig, max(240, 26 * len(top) + 60))
