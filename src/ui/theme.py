"""Visual identity for the Streamlit dashboard: palette and global CSS."""

from __future__ import annotations

from types import MappingProxyType

#: Semantic colour palette shared by CSS and Plotly charts.
PALETTE = MappingProxyType({
    "ink": "#13212E",
    "muted": "#5B6B7A",
    "line": "#DCE4E8",
    "paper": "#F5F7F6",
    "card": "#FFFFFF",
    "accent": "#0F766E",      # matched / positive
    "accent_soft": "#D7EFEA",
    "warn": "#C2410C",        # missing required
    "warn_soft": "#FDE8DC",
    "caution": "#B45309",     # missing preferred / medium
    "caution_soft": "#FEF3C7",
    "neutral": "#64748B",     # additional / low
    "neutral_soft": "#E8EDF2",
    "track": "#E6ECEF",
})

#: Score band → colour (used by the gauge and the score label).
BAND_COLORS = MappingProxyType({
    "Excellent match": PALETTE["accent"],
    "Good match": "#15803D",
    "Fair match": PALETTE["caution"],
    "Needs improvement": PALETTE["warn"],
})

#: Font stacks. IBM Plex is used when installed locally; otherwise the browser
#: falls back to system fonts. Nothing is fetched from the network.
SANS_STACK = ("'IBM Plex Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', "
              "system-ui, Roboto, 'Helvetica Neue', Arial, sans-serif")
MONO_STACK = ("'IBM Plex Mono', ui-monospace, SFMono-Regular, Menlo, Monaco, "
              "Consolas, 'Liberation Mono', monospace")

GLOBAL_CSS = f"""
<style>

html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea {{
    font-family: {SANS_STACK};
}}
.stApp {{ background: {PALETTE['paper']}; }}
.block-container {{ padding-top: 3.6rem; max-width: 1180px; }}
h1, h2, h3 {{ color: {PALETTE['ink']}; letter-spacing: -0.01em; }}

.rg-eyebrow {{
    font: 600 0.72rem {MONO_STACK}; text-transform: uppercase;
    letter-spacing: 0.12em; color: {PALETTE['accent']}; margin-bottom: 0.3rem;
}}
.rg-hero h1 {{ font-size: 2.6rem; font-weight: 700; margin: 0 0 0.4rem 0; line-height: 1.1; }}
.rg-hero p {{ color: {PALETTE['muted']}; font-size: 1.05rem; max-width: 760px; margin: 0; }}

.rg-steps {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0.75rem; margin: 1.4rem 0 1.6rem; }}
.rg-step {{ border-top: 2px solid {PALETTE['ink']}; padding-top: 0.55rem; }}
.rg-step b {{ font: 600 0.78rem {MONO_STACK}; color: {PALETTE['accent']}; }}
.rg-step div {{ font-weight: 600; color: {PALETTE['ink']}; margin-top: 0.15rem; }}
.rg-step span {{ color: {PALETTE['muted']}; font-size: 0.86rem; }}
@media (max-width: 760px) {{ .rg-steps {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}

.rg-section {{ font-weight: 700; font-size: 1.15rem; color: {PALETTE['ink']}; margin: 1.6rem 0 0.6rem; }}
.rg-sub {{ color: {PALETTE['muted']}; font-size: 0.9rem; margin: -0.4rem 0 0.8rem; }}

.rg-chip {{
    display: inline-block; padding: 0.22rem 0.6rem; margin: 0 0.3rem 0.4rem 0;
    border-radius: 999px; font-size: 0.82rem; font-weight: 500; line-height: 1.3;
    border: 1px solid transparent;
}}
.rg-chip.matched {{ background: {PALETTE['accent_soft']}; color: {PALETTE['accent']}; }}
.rg-chip.required {{ background: {PALETTE['warn_soft']}; color: {PALETTE['warn']}; }}
.rg-chip.preferred {{ background: {PALETTE['caution_soft']}; color: {PALETTE['caution']}; }}
.rg-chip.additional {{ background: {PALETTE['neutral_soft']}; color: {PALETTE['neutral']}; }}
.rg-chip small {{ opacity: 0.75; margin-left: 0.25rem; font-family: {MONO_STACK}; }}

.rg-score-label {{ font: 600 0.95rem {SANS_STACK}; text-align: center; margin-top: -0.6rem; }}

.rg-rec {{
    background: {PALETTE['card']}; border: 1px solid {PALETTE['line']};
    border-left: 4px solid var(--rg-pri); border-radius: 8px;
    padding: 0.9rem 1.1rem; margin-bottom: 0.75rem;
}}
.rg-rec-head {{ display: flex; gap: 0.6rem; align-items: baseline; flex-wrap: wrap; }}
.rg-rec-title {{ font-weight: 650; color: {PALETTE['ink']}; font-size: 1.0rem; }}
.rg-tag {{
    font: 600 0.68rem {MONO_STACK}; text-transform: uppercase; letter-spacing: 0.08em;
    padding: 0.12rem 0.45rem; border-radius: 4px; background: var(--rg-pri-soft); color: var(--rg-pri);
}}
.rg-area {{ color: {PALETTE['muted']}; font-size: 0.8rem; }}
.rg-rec p {{ margin: 0.35rem 0 0.25rem; color: {PALETTE['ink']}; font-size: 0.93rem; }}
.rg-why {{ color: {PALETTE['muted']}; font-size: 0.82rem; }}
.rg-why b {{ font-family: {MONO_STACK}; font-weight: 600; font-size: 0.74rem; }}

.rg-kv {{ display: grid; grid-template-columns: 9.5rem 1fr; gap: 0.35rem 0.8rem; font-size: 0.92rem; }}
.rg-kv dt {{ color: {PALETTE['muted']}; }}
.rg-kv dd {{ margin: 0; color: {PALETTE['ink']}; font-weight: 500; }}

[data-testid="stMetricValue"] {{ font-weight: 650; letter-spacing: -0.01em; }}
[data-testid="stSidebar"] {{ border-right: 1px solid {PALETTE['line']}; }}
</style>
"""
