"""Reusable HTML snippets rendered with ``st.markdown(..., unsafe_allow_html=True)``.

All user-derived strings are HTML-escaped before rendering.
"""

from __future__ import annotations

from html import escape
from typing import Iterable

from src.scoring.recommendation import Priority, Recommendation
from src.ui.theme import PALETTE

_PRIORITY_COLORS = {
    Priority.HIGH: (PALETTE["warn"], PALETTE["warn_soft"]),
    Priority.MEDIUM: (PALETTE["caution"], PALETTE["caution_soft"]),
    Priority.LOW: (PALETTE["neutral"], PALETTE["neutral_soft"]),
}


def chips(items: Iterable[str], kind: str, note: dict[str, str] | None = None,
          empty: str = "None") -> str:
    """Render skills as pill-shaped chips.

    Args:
        items: Labels to render.
        kind: CSS modifier (``matched``, ``required``, ``preferred``, ``additional``).
        note: Optional small suffix per item (e.g. mention counts).
        empty: Text shown when ``items`` is empty.
    """
    note = note or {}
    html = "".join(
        f'<span class="rg-chip {kind}">{escape(item)}'
        + (f"<small>{escape(note[item])}</small>" if item in note else "")
        + "</span>"
        for item in items
    )
    return html or f'<span class="rg-sub">{escape(empty)}</span>'


def recommendation_card(rec: Recommendation) -> str:
    """Render one recommendation as a card with its priority and trigger."""
    color, soft = _PRIORITY_COLORS[rec.priority]
    return (
        f'<div class="rg-rec" style="--rg-pri:{color};--rg-pri-soft:{soft}">'
        f'<div class="rg-rec-head"><span class="rg-tag">{rec.priority.label}</span>'
        f'<span class="rg-rec-title">{escape(rec.title)}</span>'
        f'<span class="rg-area">· {escape(rec.area)}</span></div>'
        f"<p>{escape(rec.detail)}</p>"
        f'<div class="rg-why"><b>WHY</b> {escape(rec.trigger)}</div></div>'
    )


def key_values(rows: list[tuple[str, str]]) -> str:
    """Render a two-column definition list."""
    body = "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in rows)
    return f'<dl class="rg-kv">{body}</dl>'


def section(title: str, subtitle: str | None = None) -> str:
    """Section heading with optional subtitle."""
    sub = f'<div class="rg-sub">{escape(subtitle)}</div>' if subtitle else ""
    return f'<div class="rg-section">{escape(title)}</div>{sub}'
