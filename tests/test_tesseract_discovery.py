"""Tesseract executable discovery: precedence, validation and consistent use.

Fake executables are tiny shell scripts in ``tmp_path``; the real machine
PATH, shell configuration and Homebrew locations are never modified.
"""

from __future__ import annotations

import io
import logging
import stat
from pathlib import Path

import pytesseract
import pytest
from PIL import Image

from src.parser import tesseract_locator
from src.parser.image_reader import ImageReader, is_tesseract_available
from src.parser.tesseract_locator import ENV_VAR, FALLBACK_PATHS, find_tesseract
from src.utils.exceptions import OCRUnavailableError

FAKE_SCRIPT = """#!/bin/sh
if [ "$1" = "--version" ]; then
  echo "tesseract 5.5.4"
  exit 0
fi
echo "$0 $*" >> "{log}"
printf 'FAKE OCR TEXT FROM SELECTED EXECUTABLE' > "$2.txt"
"""


def make_executable(path: Path, log: Path | None = None, mode: int = 0o755) -> Path:
    """Write a fake tesseract script at ``path``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(FAKE_SCRIPT.format(log=log or path.with_suffix(".log")))
    path.chmod(mode)
    return path


def no_which(_: str) -> None:
    """A PATH lookup that finds nothing."""


@pytest.fixture(autouse=True)
def isolate_discovery() -> object:
    """Reset pytesseract's global command and the availability cache."""
    original = pytesseract.pytesseract.tesseract_cmd
    is_tesseract_available.cache_clear()
    yield
    pytesseract.pytesseract.tesseract_cmd = original
    is_tesseract_available.cache_clear()


def test_fallback_order_is_apple_silicon_then_intel() -> None:
    """Homebrew fallbacks are checked in the documented order."""
    assert FALLBACK_PATHS == (Path("/opt/homebrew/bin/tesseract"), Path("/usr/local/bin/tesseract"))


def test_env_override_wins(tmp_path: Path) -> None:
    """A valid RESUMEGUARDIAN_TESSERACT_CMD beats PATH and fallbacks."""
    configured = make_executable(tmp_path / "custom" / "tesseract")
    on_path = make_executable(tmp_path / "path" / "tesseract")
    fallback = make_executable(tmp_path / "brew" / "tesseract")
    assert find_tesseract(env={ENV_VAR: str(configured)}, which=lambda _: str(on_path),
                          fallbacks=(fallback,)) == configured


def test_path_discovery(tmp_path: Path) -> None:
    """Without an override, the PATH lookup is used before fallbacks."""
    on_path = make_executable(tmp_path / "path" / "tesseract")
    fallback = make_executable(tmp_path / "brew" / "tesseract")
    assert find_tesseract(env={}, which=lambda _: str(on_path), fallbacks=(fallback,)) == on_path


def test_apple_silicon_fallback(tmp_path: Path) -> None:
    """With nothing on PATH, the first (Apple Silicon) Homebrew path is used."""
    apple = make_executable(tmp_path / "opt" / "homebrew" / "bin" / "tesseract")
    intel = make_executable(tmp_path / "usr" / "local" / "bin" / "tesseract")
    assert find_tesseract(env={}, which=no_which, fallbacks=(apple, intel)) == apple


def test_intel_fallback(tmp_path: Path) -> None:
    """If the Apple Silicon path is absent, the Intel Homebrew path is used."""
    apple = tmp_path / "opt" / "homebrew" / "bin" / "tesseract"  # does not exist
    intel = make_executable(tmp_path / "usr" / "local" / "bin" / "tesseract")
    assert find_tesseract(env={}, which=no_which, fallbacks=(apple, intel)) == intel


@pytest.mark.parametrize("kind", ["missing", "not_executable", "directory", "blank"])
def test_invalid_override_falls_back_with_warning(tmp_path: Path, kind: str,
                                                 caplog: pytest.LogCaptureFixture) -> None:
    """An unusable override is ignored (with a warning) and discovery continues."""
    target = tmp_path / "configured"
    if kind == "not_executable":
        make_executable(target, mode=0o644)
    elif kind == "directory":
        target.mkdir()
    value = "   " if kind == "blank" else str(target)
    on_path = make_executable(tmp_path / "path" / "tesseract")
    caplog.set_level(logging.WARNING)
    assert find_tesseract(env={ENV_VAR: value}, which=lambda _: str(on_path),
                          fallbacks=()) == on_path
    if kind != "blank":
        assert ENV_VAR in caplog.text


def test_non_executable_fallback_skipped(tmp_path: Path) -> None:
    """Fallback files without execute permission are not selected."""
    apple = make_executable(tmp_path / "apple" / "tesseract", mode=0o644)
    intel = make_executable(tmp_path / "intel" / "tesseract")
    assert find_tesseract(env={}, which=no_which, fallbacks=(apple, intel)) == intel


def test_nothing_found(tmp_path: Path) -> None:
    """No override, nothing on PATH and no fallbacks → None."""
    assert find_tesseract(env={}, which=no_which, fallbacks=(tmp_path / "nope",)) is None


def test_unavailable_keeps_safe_behaviour(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no executable, availability is False and OCR raises the safe error."""
    monkeypatch.setattr(tesseract_locator, "find_tesseract", lambda **_: None)
    assert is_tesseract_available() is False
    buffer = io.BytesIO()
    Image.new("L", (400, 200), "white").save(buffer, "PNG")
    with pytest.raises(OCRUnavailableError) as info:
        ImageReader().read(buffer.getvalue())
    assert "tesseract" in info.value.user_message.lower()


def test_selected_executable_used_for_check_and_ocr(tmp_path: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """The configured executable runs both the availability check and OCR."""
    log = tmp_path / "calls.log"
    fake = make_executable(tmp_path / "custom bin" / "tesseract", log=log)
    monkeypatch.setenv(ENV_VAR, str(fake))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))  # nothing else to find on PATH
    assert is_tesseract_available() is True
    assert pytesseract.pytesseract.tesseract_cmd == str(fake)

    buffer = io.BytesIO()
    Image.new("L", (400, 200), "white").save(buffer, "PNG")
    assert ImageReader().read(buffer.getvalue()) == "FAKE OCR TEXT FROM SELECTED EXECUTABLE"
    calls = log.read_text().splitlines()
    assert len(calls) == 1 and calls[0].startswith(str(fake))
    assert " -l eng " in calls[0] and "--psm 6" in calls[0]


def test_discovery_logs_no_document_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                         caplog: pytest.LogCaptureFixture) -> None:
    """Discovery logs the source of the executable, nothing about documents."""
    fake = make_executable(tmp_path / "tesseract")
    monkeypatch.setenv(ENV_VAR, str(fake))
    caplog.set_level(logging.DEBUG)
    assert is_tesseract_available() is True
    assert ENV_VAR in caplog.text
    assert stat.S_IXUSR & fake.stat().st_mode  # sanity: fixture is executable
