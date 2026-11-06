"""Project-wide logging configuration."""

from __future__ import annotations

import logging
import os

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_configured = False


def get_logger(name: str) -> logging.Logger:
    """Return a module logger, configuring the root handler exactly once.

    The log level can be overridden with the ``RESUMEGUARDIAN_LOG_LEVEL``
    environment variable (e.g. ``DEBUG``).

    Args:
        name: Logger name, normally ``__name__`` of the calling module.

    Returns:
        A configured :class:`logging.Logger`.
    """
    global _configured
    if not _configured:
        level = os.getenv("RESUMEGUARDIAN_LOG_LEVEL", "INFO").upper()
        logging.basicConfig(level=getattr(logging, level, logging.INFO), format=_LOG_FORMAT)
        # Third-party PDF libraries are extremely chatty at INFO/DEBUG.
        for noisy in ("pdfminer", "pdfplumber", "PIL"):
            logging.getLogger(noisy).setLevel(logging.WARNING)
        _configured = True
    return logging.getLogger(name)
