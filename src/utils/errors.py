"""Separate user-facing error messages from internal diagnostics."""

from __future__ import annotations

import os
import traceback

from src.utils.exceptions import ResumeGuardianError

#: Shown for any unexpected (non-ResumeGuardian) failure.
GENERIC_ERROR_MESSAGE = "Something went wrong while processing this document. Please try another file."


def describe_error(exc: BaseException) -> str:
    """Return a message that is safe to display to the user.

    Known errors expose their curated ``user_message``; anything else gets a
    generic sentence so raw library messages and paths never reach the UI.
    """
    if isinstance(exc, ResumeGuardianError):
        return exc.user_message
    return GENERIC_ERROR_MESSAGE


def diagnostic_summary(exc: BaseException) -> str:
    """Describe where an exception happened without including its message.

    Exception messages can quote document content (e.g. XML parser errors), so
    only the exception type and the innermost stack frame are reported, e.g.
    ``"BadZipFile at zipfile/__init__.py:1416 in _RealGetContents"``.
    """
    frames = traceback.extract_tb(exc.__traceback__)
    if not frames:
        return type(exc).__name__
    last = frames[-1]
    location = os.path.join(os.path.basename(os.path.dirname(last.filename)),
                            os.path.basename(last.filename))
    return f"{type(exc).__name__} at {location}:{last.lineno} in {last.name}"
