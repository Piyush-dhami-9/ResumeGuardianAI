"""Shared rules for turning annotation records into reference labels.

These rules are used for every schema version, so v1 and v2 datasets are
evaluated identically.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.config import SKILLS_DB_PATH

#: Importance precedence for a skill mentioned several times in one job description.
IMPORTANCE_PRECEDENCE = ("required", "preferred", "negated")


def aggregate_job_importance(mentions: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """Per-skill importance from per-mention annotations (audit finding H1).

    The rule mirrors the application (``SkillExtractor.extract_job_skills``:
    a skill is required if *any* mention is required) and is independent of
    mention order:

    * any ``required`` mention -> ``required``;
    * otherwise any ``preferred`` mention -> ``preferred``;
    * otherwise (every mention ``negated``) -> ``negated``.

    The application has no negated class: it reads "not required" as a
    preferred marker. A negated-only skill is therefore one the job does not
    request, and extracting it is reported separately (``negated_skills_extracted``).
    """
    seen: dict[str, set[str]] = {}
    for mention in mentions:
        seen.setdefault(mention["skill"], set()).add(mention["importance"])
    return {skill: next(level for level in IMPORTANCE_PRECEDENCE if level in levels)
            for skill, levels in seen.items()}


def used_skills(mentions: Iterable[Mapping[str, Any]]) -> set[str]:
    """Resume skills with at least one ``used`` mention (order-independent)."""
    return {m["skill"] for m in mentions if m["context"] == "used"}


def canonical_json(value: Any) -> bytes:
    """Deterministic JSON encoding used for record hashes."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    """Hex SHA-256 of ``data``."""
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    """Hex SHA-256 of a file's bytes."""
    return sha256_bytes(path.read_bytes())


def rating_sha256(rater: str, rating: Mapping[str, Any]) -> str:
    """Hash identifying one rater's rating of one pair (used by adjudication sources)."""
    return sha256_bytes(canonical_json({"rater": rater, "rating": dict(rating)}))


@dataclass(frozen=True)
class SkillVocabulary:
    """Canonical skill names, categories and every alias, read from the skill database CSV."""

    categories: Mapping[str, str]          # canonical name -> category
    lookup: Mapping[str, str]              # lower-case name/alias/ambiguous term -> canonical name

    @property
    def names(self) -> frozenset[str]:
        return frozenset(self.categories)

    def canonical_for(self, name: str) -> str | None:
        """The canonical name ``name`` refers to, if it is a known name or alias."""
        return self.lookup.get(name.strip().lower())


@lru_cache(maxsize=4)
def skill_vocabulary(path: Path = SKILLS_DB_PATH) -> SkillVocabulary:
    """Read (never modify) the skill database."""
    categories: dict[str, str] = {}
    lookup: dict[str, str] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            name = row["skill"].strip()
            categories[name] = row["category"].strip()
            terms = [name] + [t for column in ("aliases", "ambiguous_terms")
                              for t in (row.get(column) or "").split("|")]
            for term in terms:
                if term.strip():
                    lookup.setdefault(term.strip().lower(), name)
    return SkillVocabulary(categories, lookup)


def skills_db_sha256(path: Path = SKILLS_DB_PATH) -> str:
    """Checksum of the skill database, recorded with every evaluation run."""
    return file_sha256(path)
