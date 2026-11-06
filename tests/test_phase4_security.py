"""Phase 4 security and reliability regression tests.

All OCR is mocked, so these tests run with or without Tesseract installed.
They never read real system files: path tests use pytest's ``tmp_path``.
"""

from __future__ import annotations

import io
import logging
import re
import sys
import tomllib
from pathlib import Path

import pypdfium2 as pdfium
import pytesseract
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from generate_samples import write_pdf  # noqa: E402

from src.config import DATA_DIR, DEFAULT_LIMITS, SecurityLimits  # noqa: E402
from src.parser import DocumentParser, build_job_parser  # noqa: E402
from src.parser.docx_reader import DocxReader  # noqa: E402
from src.parser.image_reader import ImageReader  # noqa: E402
from src.parser.pdf_reader import PdfReader  # noqa: E402
from src.parser.txt_reader import TxtReader  # noqa: E402
from src.pipeline import ResumeAnalyzer  # noqa: E402
from src.utils.errors import GENERIC_ERROR_MESSAGE, describe_error  # noqa: E402
from src.utils.exceptions import (  # noqa: E402
    DocumentLimitError,
    DocumentParsingError,
    EmptyDocumentError,
    OCRUnavailableError,
    ResumeGuardianError,
    UnsafePathError,
    UnsupportedFileTypeError,
)
from src.utils.privacy import document_id  # noqa: E402

RESUME_DIR = DATA_DIR / "resumes"
JOB_DIR = DATA_DIR / "jobs"
OCR_TEXT = "Python developer with Docker experience"
#: Fragments of raw library errors that must never reach the user.
RAW_FRAGMENTS = ("Root", "zip", "Traceback", "Errno", "XRef", "EOF", "lxml", "KeyError",
                 "cannot identify", "Content_Types", "secret-internal-detail")


# --------------------------------------------------------------------------- #
# Fixtures and builders
# --------------------------------------------------------------------------- #
@pytest.fixture()
def fake_ocr(monkeypatch: pytest.MonkeyPatch) -> list[Image.Image]:
    """Pretend Tesseract is installed; record every image sent to OCR."""
    calls: list[Image.Image] = []

    def image_to_string(image: Image.Image, **_: object) -> str:
        calls.append(image.copy())
        return OCR_TEXT

    monkeypatch.setattr("src.parser.image_reader.pytesseract.image_to_string", image_to_string)
    monkeypatch.setattr("src.parser.image_reader.is_tesseract_available", lambda: True)
    monkeypatch.setattr("src.parser.pdf_reader.is_tesseract_available", lambda: True)
    return calls


@pytest.fixture()
def no_tesseract(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretend Tesseract is missing."""
    monkeypatch.setattr("src.parser.image_reader.is_tesseract_available", lambda: False)
    monkeypatch.setattr("src.parser.pdf_reader.is_tesseract_available", lambda: False)


def image_pdf(pages: int, size: tuple[int, int] = (850, 1100), resolution: float = 100.0) -> bytes:
    """A scanned-style PDF: one blank image per page (letter size by default)."""
    images = [Image.new("L", size, "white") for _ in range(pages)]
    buffer = io.BytesIO()
    images[0].save(buffer, "PDF", save_all=True, append_images=images[1:], resolution=resolution)
    return buffer.getvalue()


def text_pdf(tmp_path: Path, text: str) -> bytes:
    """A digital PDF with a real text layer."""
    path = tmp_path / "text.pdf"
    write_pdf(text, path)
    return path.read_bytes()


def merge_pdfs(*documents: bytes) -> bytes:
    """Concatenate PDFs page by page."""
    merged = pdfium.PdfDocument.new()
    for data in documents:
        merged.import_pages(pdfium.PdfDocument(data))
    buffer = io.BytesIO()
    merged.save(buffer)
    return buffer.getvalue()


def png_bytes(image: Image.Image) -> bytes:
    """Encode an image as PNG."""
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def assert_safe(exc: ResumeGuardianError) -> None:
    """The user-facing message exists and leaks no internal detail."""
    message = exc.user_message
    assert message and len(message) < 200
    for fragment in RAW_FRAGMENTS:
        assert fragment not in message, (fragment, message)


# =========================================================================== #
# Configuration
# =========================================================================== #
def test_limits_are_central_and_consistent_with_streamlit() -> None:
    """All limits live in one config object and match Streamlit's upload limit."""
    limits = DEFAULT_LIMITS
    assert limits.max_pdf_pages == 30
    assert limits.max_ocr_pages == 15
    assert limits.ocr_dpi == 200
    assert 0 < limits.max_render_pixels <= limits.max_image_pixels
    assert limits.max_ocr_total_pixels >= limits.max_render_pixels
    streamlit = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text())
    assert streamlit["server"]["maxUploadSize"] * 1024 * 1024 == limits.max_upload_bytes


# =========================================================================== #
# Task A: PDF resource limits (OCR mocked)
# =========================================================================== #
def test_text_pdf_needs_no_ocr(fake_ocr: list[Image.Image]) -> None:
    """Ordinary text PDFs are extracted without OCR."""
    doc = DocumentParser().parse(RESUME_DIR / "resume_ml_engineer.pdf")
    assert "Kubernetes" in doc.text
    assert fake_ocr == []


def test_scanned_pdf_within_limits_uses_configured_dpi(fake_ocr: list[Image.Image]) -> None:
    """Scanned pages are OCR'd at the configured DPI (200), not 300."""
    doc = DocumentParser().parse(image_pdf(3), "scan.pdf")
    assert OCR_TEXT in doc.text
    assert len(fake_ocr) == 3
    for img in fake_ocr:  # 8.5 x 11 in at 200 DPI (±1 px rounding)
        assert abs(img.width - 1700) <= 1 and abs(img.height - 2200) <= 1


def test_pdf_page_limit_rejected_before_ocr(fake_ocr: list[Image.Image]) -> None:
    """A PDF over the page limit is rejected before any page is OCR'd."""
    with pytest.raises(DocumentLimitError) as info:
        DocumentParser().parse(image_pdf(31, size=(85, 110), resolution=10), "big.pdf")
    assert fake_ocr == []
    assert "page" in info.value.user_message.lower()
    assert_safe(info.value)


def test_ocr_page_limit_rejected_before_ocr(fake_ocr: list[Image.Image]) -> None:
    """More scanned pages than the OCR limit are rejected before OCR starts."""
    with pytest.raises(DocumentLimitError) as info:
        DocumentParser().parse(image_pdf(16, size=(85, 110), resolution=10), "scan.pdf")
    assert fake_ocr == []
    assert "scanned" in info.value.user_message.lower()


def test_mixed_text_and_scanned_pages(tmp_path: Path, fake_ocr: list[Image.Image]) -> None:
    """Only image pages are OCR'd; text pages keep their text layer."""
    data = merge_pdfs(text_pdf(tmp_path, "Senior engineer with Kubernetes and Terraform skills"),
                      image_pdf(2))
    doc = DocumentParser().parse(data, "mixed.pdf")
    assert "Kubernetes" in doc.text and OCR_TEXT in doc.text
    assert len(fake_ocr) == 2


def test_large_page_rendered_within_pixel_budget(fake_ocr: list[Image.Image]) -> None:
    """An oversized page is rendered at a reduced DPI that fits the pixel budget."""
    limits = SecurityLimits(max_render_pixels=2_000_000)
    reader = PdfReader(limits=limits)
    reader.read(image_pdf(1, size=(120, 120), resolution=10))  # 12 x 12 in: 5.8 MP at 200 DPI
    (image,) = fake_ocr
    assert image.width * image.height <= limits.max_render_pixels


def test_page_too_large_for_minimum_dpi_rejected(fake_ocr: list[Image.Image]) -> None:
    """A page that cannot fit the budget even at the minimum DPI is rejected."""
    limits = SecurityLimits(max_render_pixels=1_000_000)
    with pytest.raises(DocumentLimitError):
        PdfReader(limits=limits).read(image_pdf(1, size=(400, 400), resolution=2))  # 200 x 200 in
    assert fake_ocr == []


def test_total_ocr_workload_limit(fake_ocr: list[Image.Image]) -> None:
    """The total rendered OCR area per document is capped."""
    limits = SecurityLimits(max_ocr_total_pixels=8_000_000)  # about two letter pages at 200 DPI
    with pytest.raises(DocumentLimitError):
        PdfReader(limits=limits).read(image_pdf(3))
    assert len(fake_ocr) <= 2


def test_empty_pdf(fake_ocr: list[Image.Image]) -> None:
    """A PDF with no pages yields a safe 'no text' error."""
    buffer = io.BytesIO()
    pdfium.PdfDocument.new().save(buffer)
    with pytest.raises(EmptyDocumentError) as info:
        DocumentParser().parse(buffer.getvalue(), "empty.pdf")
    assert_safe(info.value)


def test_malformed_pdf_safe_message() -> None:
    """Malformed PDFs produce a friendly message, not pdfminer internals."""
    with pytest.raises(DocumentParsingError) as info:
        DocumentParser().parse(b"%PDF-1.4 garbage", "bad.pdf")
    assert info.value.user_message == (
        "The uploaded PDF could not be read. Please check that it is a valid PDF.")
    assert_safe(info.value)


def test_ocr_failure_safe_message(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Tesseract crash becomes a safe, typed error."""
    def broken(*_: object, **__: object) -> str:
        raise pytesseract.TesseractError(1, "secret-internal-detail")

    monkeypatch.setattr("src.parser.image_reader.pytesseract.image_to_string", broken)
    monkeypatch.setattr("src.parser.image_reader.is_tesseract_available", lambda: True)
    monkeypatch.setattr("src.parser.pdf_reader.is_tesseract_available", lambda: True)
    with pytest.raises(DocumentParsingError) as info:
        DocumentParser().parse(image_pdf(1), "scan.pdf")
    assert_safe(info.value)


def test_scanned_pdf_without_tesseract(no_tesseract: None) -> None:
    """A scanned-only PDF without Tesseract explains that OCR is unavailable."""
    with pytest.raises(OCRUnavailableError) as info:
        DocumentParser().parse(image_pdf(2), "scan.pdf")
    assert "tesseract" in info.value.user_message.lower()


def test_mixed_pdf_without_tesseract_keeps_text_pages(tmp_path: Path, no_tesseract: None) -> None:
    """Without Tesseract, text pages of a mixed PDF are still extracted."""
    data = merge_pdfs(text_pdf(tmp_path, "Senior engineer with Kubernetes skills"), image_pdf(1))
    assert "Kubernetes" in DocumentParser().parse(data, "mixed.pdf").text


# =========================================================================== #
# Task B: filesystem access
# =========================================================================== #
@pytest.fixture()
def sandbox(tmp_path: Path) -> tuple[Path, Path]:
    """An approved root plus a harmless 'secret' file outside it."""
    root = tmp_path / "root"
    root.mkdir()
    (root / "ok.txt").write_text("Python developer")
    secret = tmp_path / "outside_secret.txt"
    secret.write_text("harmless fixture outside the approved root")
    return root, secret


def test_sample_paths_still_work() -> None:
    """Bundled samples (inside data/) parse through both parsers."""
    assert DocumentParser().parse(RESUME_DIR / "resume_data_scientist.txt").word_count > 100
    assert build_job_parser().parse(JOB_DIR / "job_ml_engineer.pdf").word_count > 50


def test_in_memory_upload() -> None:
    """Uploads are parsed from memory (a named file-like object)."""
    upload = io.BytesIO((RESUME_DIR / "resume_data_scientist.txt").read_bytes())
    upload.name = "my upload.txt"
    assert "Data Scientist" in DocumentParser().parse(upload).text


def test_absolute_path_outside_roots_rejected(sandbox: tuple[Path, Path]) -> None:
    """Default parser refuses files outside the bundled data directory."""
    _, secret = sandbox
    with pytest.raises(UnsafePathError) as info:
        DocumentParser().parse(secret)
    assert str(secret) not in info.value.user_message


def test_parent_traversal_rejected(sandbox: tuple[Path, Path]) -> None:
    """'..' cannot climb out of an approved root."""
    root, secret = sandbox
    with pytest.raises(UnsafePathError):
        DocumentParser(allowed_roots=(root,)).parse(root / ".." / secret.name)


def test_symlink_escape_rejected(sandbox: tuple[Path, Path]) -> None:
    """A symlink inside the root that points outside it is rejected."""
    root, secret = sandbox
    link = root / "link.txt"
    link.symlink_to(secret)
    with pytest.raises(UnsafePathError):
        DocumentParser(allowed_roots=(root,)).parse(link)


def test_path_inside_custom_root_allowed(sandbox: tuple[Path, Path]) -> None:
    """Explicitly approved roots (e.g. test fixtures) work."""
    root, _ = sandbox
    assert DocumentParser(allowed_roots=(root,)).parse(root / "ok.txt").text == "Python developer"


def test_missing_file_and_directory(sandbox: tuple[Path, Path]) -> None:
    """Nonexistent files and directories give safe errors."""
    root, _ = sandbox
    parser = DocumentParser(allowed_roots=(root,))
    for target in (root / "missing.txt", root):
        with pytest.raises(DocumentParsingError) as info:
            parser.parse(target)
        assert str(root) not in info.value.user_message


def test_unsupported_path_type(sandbox: tuple[Path, Path]) -> None:
    """An approved path with an unsupported extension is rejected by type."""
    root, _ = sandbox
    (root / "cv.rtf").write_text("{\\rtf1 hi}")
    with pytest.raises(UnsupportedFileTypeError):
        DocumentParser(allowed_roots=(root,)).parse(root / "cv.rtf")


def test_readers_do_not_open_paths(sandbox: tuple[Path, Path]) -> None:
    """Low-level readers accept bytes or file objects only, never paths."""
    _, secret = sandbox
    for reader in (TxtReader(), DocxReader(), PdfReader(), ImageReader()):
        with pytest.raises(UnsafePathError):
            reader.read(secret)
        with pytest.raises(UnsafePathError):
            reader.read(str(secret))


def test_pipeline_rejects_outside_paths(sandbox: tuple[Path, Path]) -> None:
    """The analysis facade inherits the path policy."""
    _, secret = sandbox
    with pytest.raises(UnsafePathError):
        ResumeAnalyzer().analyze_files(secret, JOB_DIR / "job_data_scientist.txt")


# =========================================================================== #
# Task C: safe error handling
# =========================================================================== #
def test_invalid_docx_safe_message() -> None:
    """Broken DOCX archives give a friendly message."""
    with pytest.raises(DocumentParsingError) as info:
        DocumentParser().parse(b"PK\x03\x04" + b"\x00" * 200, "cv.docx")
    assert "Word" in info.value.user_message
    assert_safe(info.value)


def test_unsupported_file_safe_message() -> None:
    """Unsupported types do not echo the user's extension back."""
    with pytest.raises(UnsupportedFileTypeError) as info:
        DocumentParser().parse(b"{\\rtf1 hello}", "evil<script>.rtf")
    assert "<script>" not in info.value.user_message
    assert "not supported" in info.value.user_message


def test_unexpected_reader_exception_is_wrapped(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unexpected bug inside a reader becomes a typed, safe error."""
    def boom(self: DocxReader, data: bytes) -> str:
        raise RuntimeError("secret-internal-detail /Users/someone/cv.docx")

    monkeypatch.setattr(DocxReader, "_extract_text", boom)
    with pytest.raises(DocumentParsingError) as info:
        DocumentParser().parse((RESUME_DIR / "resume_web_developer.docx").read_bytes(), "cv.docx")
    assert_safe(info.value)
    assert "/Users" not in info.value.user_message


def test_describe_error_never_leaks() -> None:
    """The UI helper maps any exception to a safe message."""
    assert describe_error(RuntimeError("secret-internal-detail")) == GENERIC_ERROR_MESSAGE
    assert describe_error(OCRUnavailableError("internal")).lower().startswith("ocr is unavailable")
    assert "secret" not in describe_error(DocumentParsingError("secret-internal-detail"))


# =========================================================================== #
# Task D: privacy-conscious logging
# =========================================================================== #
CANDIDATE_FILE = "John_Doe_Resume_123456.pdf"
CANDIDATE_TEXT = "John Doe\njohn.doe@example.com | +1 415 555 0100\nPython developer, 12 Elm Street"
PII = ("John_Doe", "John Doe", "123456", "john.doe@example.com", "555 0100", "Elm Street")


def _assert_no_pii(caplog: pytest.LogCaptureFixture) -> None:
    for fragment in PII:
        assert fragment not in caplog.text, fragment


def test_successful_parse_logs_no_pii(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Successful parsing logs an anonymous id and category, never names or text."""
    caplog.set_level(logging.DEBUG)
    DocumentParser().parse(text_pdf(tmp_path, CANDIDATE_TEXT), CANDIDATE_FILE)
    _assert_no_pii(caplog)
    assert re.search(r"doc=[0-9a-f]{12}", caplog.text)
    assert ".pdf" in caplog.text


def test_failed_parse_logs_category_not_pii(caplog: pytest.LogCaptureFixture) -> None:
    """Failures log the reader and error category without personal data."""
    caplog.set_level(logging.DEBUG)
    with pytest.raises(DocumentParsingError):
        DocumentParser().parse(b"%PDF-1.4 garbage", CANDIDATE_FILE)
    _assert_no_pii(caplog)
    assert "PdfReader" in caplog.text and "Traceback" not in caplog.text


def test_unexpected_error_logs_no_message(monkeypatch: pytest.MonkeyPatch,
                                          caplog: pytest.LogCaptureFixture) -> None:
    """Exception messages (which may quote the document) are not logged."""
    def boom(self: TxtReader, data: bytes) -> str:
        raise RuntimeError("John Doe john.doe@example.com")

    monkeypatch.setattr(TxtReader, "_extract_text", boom)
    caplog.set_level(logging.DEBUG)
    with pytest.raises(DocumentParsingError):
        DocumentParser().parse(CANDIDATE_TEXT.encode(), "John_Doe_Resume_123456.txt")
    _assert_no_pii(caplog)
    assert "RuntimeError" in caplog.text  # the category survives


def test_full_analysis_logs_no_pii(caplog: pytest.LogCaptureFixture) -> None:
    """End-to-end analysis of uploads logs nothing identifying."""
    caplog.set_level(logging.DEBUG)
    ResumeAnalyzer().analyze_files(CANDIDATE_TEXT.encode(), b"Python developer with Docker",
                                   "John_Doe_Resume_123456.txt", "John_Doe_job.txt")
    _assert_no_pii(caplog)


def test_document_id_is_keyed() -> None:
    """Ids are stable within a process but not a plain hash of the name."""
    import hashlib

    first = document_id(CANDIDATE_FILE)
    assert first == document_id(CANDIDATE_FILE)
    assert first != document_id("Jane_Roe_Resume.pdf")
    assert first not in hashlib.sha256(CANDIDATE_FILE.encode()).hexdigest()
    assert first not in hashlib.md5(CANDIDATE_FILE.encode()).hexdigest()  # noqa: S324


# =========================================================================== #
# Task E: no external font requests
# =========================================================================== #
def test_no_external_font_urls() -> None:
    """No source file loads fonts (or anything else) from a remote host."""
    offenders = []
    for path in [ROOT / "app.py", *sorted((ROOT / "src").rglob("*.py"))]:
        text = path.read_text()
        if re.search(r"fonts\.(googleapis|gstatic)\.com|@import\s+url\(\s*['\"]?https?:", text):
            offenders.append(path.name)
    assert offenders == []


# =========================================================================== #
# Task F: TXT and image validation
# =========================================================================== #
@pytest.mark.parametrize("text", [
    "Python developer",
    "Résumé: São Paulo, 東京, Москва, Zürich, Kraków",
    "Skills: C++, C#, Node.js and CI/CD; 50% faster",
])
def test_legitimate_text_accepted(text: str) -> None:
    """Normal, UTF-8, non-English and symbol-heavy text is accepted."""
    assert DocumentParser().parse(text.encode("utf-8"), "cv.txt").text == text


@pytest.mark.parametrize("data", [
    bytes(range(256)) * 10,                         # arbitrary binary
    b"Python developer" + b"\x00" * 64 + b"more",   # null bytes
    b"\x01\x02\x03\x04\x05\x06\x07\x08\x0e\x0f" * 50 + b" text",  # control characters
])
def test_binary_txt_rejected(data: bytes) -> None:
    """Binary content renamed to .txt is rejected with a clear message."""
    with pytest.raises(DocumentParsingError) as info:
        DocumentParser().parse(data, "resume.txt")
    assert "text" in info.value.user_message.lower()
    assert_safe(info.value)


def test_utf16_with_bom_still_accepted() -> None:
    """UTF-16 files contain null bytes but are legitimate text."""
    assert DocumentParser().parse("Café résumé".encode("utf-16"), "cv.txt").text == "Café résumé"


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_normal_images_ocr(fake_ocr: list[Image.Image], fmt: str) -> None:
    """Ordinary JPG and PNG resumes are OCR'd as grayscale images."""
    buffer = io.BytesIO()
    Image.new("RGB", (1200, 1600), "white").save(buffer, fmt)
    name = "cv.png" if fmt == "PNG" else "cv.jpg"
    assert DocumentParser().parse(buffer.getvalue(), name).text == OCR_TEXT
    assert fake_ocr[0].mode == "L"


@pytest.mark.parametrize("data", [
    b"\x89PNG\r\n\x1a\n" + b"not really an image" * 10,   # corrupt
])
def test_corrupt_image_safe_error(fake_ocr: list[Image.Image], data: bytes) -> None:
    """Corrupt images give a friendly error and never reach OCR."""
    with pytest.raises(DocumentParsingError) as info:
        DocumentParser().parse(data, "cv.png")
    assert "image" in info.value.user_message.lower()
    assert_safe(info.value)
    assert fake_ocr == []


def test_truncated_image_safe_error(fake_ocr: list[Image.Image]) -> None:
    """A truncated PNG is reported safely."""
    full = png_bytes(Image.effect_noise((600, 600), 64).convert("RGB"))
    with pytest.raises(DocumentParsingError) as info:
        DocumentParser().parse(full[: len(full) // 2], "cv.png")
    assert_safe(info.value)
    assert fake_ocr == []


def test_image_over_pixel_limit_rejected_before_decode(fake_ocr: list[Image.Image]) -> None:
    """Images above the decoded-pixel limit are rejected from the header alone."""
    limits = SecurityLimits(max_image_pixels=1_000_000)
    with pytest.raises(DocumentLimitError):
        ImageReader(limits=limits).read(png_bytes(Image.new("L", (1200, 1000), "white")))
    assert fake_ocr == []


def test_image_near_pixel_limit_accepted(fake_ocr: list[Image.Image]) -> None:
    """An image just under the limit is processed."""
    limits = SecurityLimits(max_image_pixels=1_000_000)
    assert ImageReader(limits=limits).read(png_bytes(Image.new("L", (999, 1000), "white"))) == OCR_TEXT


def test_upscaling_is_bounded(fake_ocr: list[Image.Image]) -> None:
    """Tall, thin images are not upscaled past the pixel limit."""
    DocumentParser().parse(png_bytes(Image.new("L", (100, 5000), "white")), "cv.png")
    (image,) = fake_ocr
    assert image.width * image.height <= DEFAULT_LIMITS.max_image_pixels


@pytest.mark.parametrize("mode", ["CMYK", "I;16", "1", "LA", "P", "RGBA"])
def test_unusual_colour_modes(fake_ocr: list[Image.Image], mode: str) -> None:
    """Unusual colour modes are converted safely to grayscale for OCR."""
    image = Image.new(mode, (800, 1000))
    buffer = io.BytesIO()
    image.save(buffer, "TIFF" if mode == "CMYK" else "PNG")
    if mode == "CMYK":  # JPEG supports CMYK and is an accepted upload type
        buffer = io.BytesIO()
        image.save(buffer, "JPEG")
    name = "cv.jpg" if mode == "CMYK" else "cv.png"
    assert DocumentParser().parse(buffer.getvalue(), name).text == OCR_TEXT
    assert fake_ocr[0].mode == "L"
