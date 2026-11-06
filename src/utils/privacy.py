"""Helpers that keep candidate-identifying data out of logs."""

from __future__ import annotations

import hashlib
import hmac
import secrets

#: Per-process random key. Identifiers are stable within one run (so related
#: log lines can be correlated) but cannot be reversed or recomputed from a
#: guessed filename, and differ between runs.
_LOG_KEY = secrets.token_bytes(32)


def document_id(name: str | None) -> str:
    """Return a short, keyed, non-reversible identifier for a document name.

    Args:
        name: Original filename (may contain a candidate's name) or ``None``.

    Returns:
        12 hexadecimal characters, safe to write to logs.
    """
    digest = hmac.new(_LOG_KEY, (name or "").encode("utf-8", "replace"), hashlib.sha256)
    return digest.hexdigest()[:12]
