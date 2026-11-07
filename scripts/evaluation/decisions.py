"""Read the project-owner decision register (``eval/DECISIONS.md``).

The register lists every provisional rule and policy value the framework applies
by default. Reports name the decisions still pending, so a provisional default is
never presented as approved policy.
"""

from __future__ import annotations

import re
from pathlib import Path

REGISTER = Path(__file__).resolve().parents[2] / "eval" / "DECISIONS.md"
_ROW = re.compile(r"^\|\s*(D\d+[a-z]?)\s*\|(.*)\|\s*$")


def register(path: Path = REGISTER) -> dict[str, str]:
    """Decision id -> status cell, from the register table."""
    if not path.is_file():
        return {}
    rows: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _ROW.match(line.strip())
        if match:
            rows[match.group(1)] = match.group(2).split("|")[-1].strip()
    return rows


def pending(path: Path = REGISTER) -> list[str]:
    """Ids of decisions whose status is not yet approved or rejected."""
    return [decision for decision, status in register(path).items()
            if not status.lower().startswith(("approved", "rejected"))]
