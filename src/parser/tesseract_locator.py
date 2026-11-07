"""Locate the Tesseract executable independently of how the app was launched.

Login-shell PATH changes (e.g. ``~/.zprofile``) are invisible to processes
started by IDEs, launchd or cron, so relying on PATH alone makes OCR
availability depend on the launch method. Discovery order:

1. ``RESUMEGUARDIAN_TESSERACT_CMD`` (if set and pointing to an executable file)
2. ``tesseract`` on the current process PATH
3. ``/opt/homebrew/bin/tesseract`` (Homebrew on Apple Silicon)
4. ``/usr/local/bin/tesseract`` (Homebrew on Intel Macs, common on Linux)

An override that is set but unusable is reported with a warning and
discovery continues. The machine's PATH and shell configuration are never
modified; the selected path is only given to pytesseract for this process.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path

from src.utils.logger import get_logger

logger = get_logger(__name__)

#: Environment variable holding an explicit path to the Tesseract executable.
ENV_VAR = "RESUMEGUARDIAN_TESSERACT_CMD"
#: Well-known install locations checked after PATH, in order.
FALLBACK_PATHS: tuple[Path, ...] = (
    Path("/opt/homebrew/bin/tesseract"),
    Path("/usr/local/bin/tesseract"),
)


def is_executable_file(path: Path) -> bool:
    """True if ``path`` is a regular file the current user may execute."""
    return path.is_file() and os.access(path, os.X_OK)


def find_tesseract(
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    fallbacks: tuple[Path, ...] = FALLBACK_PATHS,
) -> Path | None:
    """Return the Tesseract executable to use, or ``None`` if none is found.

    Args:
        env: Environment to read the override from (defaults to ``os.environ``).
        which: PATH lookup function (``shutil.which``; injectable for tests).
        fallbacks: Install locations checked after PATH.
    """
    env = os.environ if env is None else env
    configured = env.get(ENV_VAR, "").strip()
    if configured:
        candidate = Path(configured).expanduser()
        if is_executable_file(candidate):
            logger.info("Using Tesseract from %s", ENV_VAR)
            return candidate
        logger.warning("%s is set but is not an executable file; trying PATH and "
                       "standard locations instead", ENV_VAR)

    on_path = which("tesseract")
    if on_path and is_executable_file(Path(on_path)):
        logger.info("Using Tesseract found on PATH")
        return Path(on_path)

    for candidate in fallbacks:
        if is_executable_file(candidate):
            logger.info("Using Tesseract from standard location %s", candidate)
            return candidate
    return None
