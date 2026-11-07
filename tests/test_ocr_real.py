"""Real OCR verification (Tesseract must be installed and on PATH).

The whole module is skipped when Tesseract is unavailable; the mocked
security tests in ``test_phase4_security.py`` run regardless. Fixtures are
generated images and PDFs, never personal documents.
"""

from __future__ import annotations

import io
import sys
import time
from pathlib import Path

import pypdfium2 as pdfium
import pytesseract
import pytest
from PIL import Image, ImageDraw, ImageFont

from src.config import DATA_DIR, SecurityLimits
from src.parser import DocumentParser
from src.parser.image_reader import (
    OCR_FAILED_MESSAGE,
    ImageReader,
    is_tesseract_available,
)
from src.parser.pdf_reader import PdfReader
from src.pipeline import ResumeAnalyzer
from src.utils.exceptions import (
    DocumentLimitError,
    DocumentParsingError,
    EmptyDocumentError,
)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from generate_samples import write_pdf  # noqa: E402

pytestmark = pytest.mark.skipif(not is_tesseract_available(), reason="Tesseract not installed")

LINES = ["Jordan Lee - Software Engineer", "Skills: Python, Docker, Kubernetes, SQL",
         "Built REST APIs and data pipelines on AWS"]
KEYWORDS = ("python", "docker", "kubernetes", "sql", "aws")


def text_image(lines: list[str] = LINES, size: tuple[int, int] = (1700, 2200),
               font_size: int = 64) -> Image.Image:
    """A white page with dark text, like a clean scan.

    64 px is about 12 pt text scanned at 300 DPI. At 36–48 px Tesseract 5.5 misreads
    Pillow's default font ("SQL" → "SOL", "APIs" → "APls"), with or without our
    preprocessing, so smaller sizes would test Tesseract's accuracy, not our pipeline.
    """
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=font_size)
    for row, line in enumerate(lines):
        draw.text((100, 150 + row * int(font_size * 1.8)), line, fill="black", font=font)
    return image


def encode(image: Image.Image, fmt: str, **kwargs: object) -> bytes:
    """Encode an image (or a scanned-style PDF page) to bytes."""
    buffer = io.BytesIO()
    image.save(buffer, fmt, **kwargs)
    return buffer.getvalue()


def scanned_pdf(pages: int = 1) -> bytes:
    """Image-only PDF, 8.5 x 11 in pages (1700 x 2200 px at 200 DPI)."""
    images = [text_image() for _ in range(pages)]
    buffer = io.BytesIO()
    images[0].save(buffer, "PDF", save_all=True, append_images=images[1:], resolution=200.0)
    return buffer.getvalue()


def found_keywords(text: str) -> set[str]:
    """Which expected keywords OCR recovered."""
    lowered = text.lower()
    return {word for word in KEYWORDS if word in lowered}


@pytest.fixture()
def ocr_spy(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, int]]:
    """Record the size of every image sent to the *real* Tesseract."""
    real = pytesseract.image_to_string
    sizes: list[tuple[int, int]] = []

    def spy(image: Image.Image, *args: object, **kwargs: object) -> str:
        sizes.append(image.size)
        return real(image, *args, **kwargs)

    monkeypatch.setattr("src.parser.image_reader.pytesseract.image_to_string", spy)
    return sizes


# --------------------------------------------------------------------------- #
# Environment
# --------------------------------------------------------------------------- #
def test_tesseract_and_english_data_available() -> None:
    """The Python process can run Tesseract 5 with English language data."""
    assert pytesseract.get_tesseract_version().major >= 5
    assert "eng" in pytesseract.get_languages()


# --------------------------------------------------------------------------- #
# Formats
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(("fmt", "name"), [("PNG", "cv.png"), ("JPEG", "cv.jpg"), ("JPEG", "cv.jpeg")])
def test_real_ocr_images(fmt: str, name: str) -> None:
    """PNG, JPG and JPEG resumes are read by real OCR."""
    doc = DocumentParser().parse(encode(text_image(), fmt, quality=90) if fmt == "JPEG"
                                 else encode(text_image(), fmt), name)
    assert found_keywords(doc.text) == set(KEYWORDS), doc.text


def test_real_ocr_bundled_sample() -> None:
    """The bundled 'scanned' sample resume is readable."""
    doc = DocumentParser().parse(DATA_DIR / "resumes" / "resume_fresher.png")
    assert {"python", "html", "css"} <= set(doc.text.lower().replace(",", " ").split())


def test_real_ocr_scanned_pdf(ocr_spy: list[tuple[int, int]]) -> None:
    """A scanned PDF is rendered at 200 DPI and read by real OCR."""
    doc = DocumentParser().parse(scanned_pdf(2), "scan.pdf")
    assert found_keywords(doc.text) == set(KEYWORDS), doc.text
    assert len(ocr_spy) == 2
    for width, height in ocr_spy:
        assert abs(width - 1700) <= 1 and abs(height - 2200) <= 1


def test_real_ocr_mixed_pdf(tmp_path: Path, ocr_spy: list[tuple[int, int]]) -> None:
    """Only the image page of a mixed PDF goes to OCR; both pages contribute text."""
    text_path = tmp_path / "text.pdf"
    write_pdf("Text layer page: Terraform and Ansible automation", text_path)
    merged = pdfium.PdfDocument.new()
    merged.import_pages(pdfium.PdfDocument(text_path.read_bytes()))
    merged.import_pages(pdfium.PdfDocument(scanned_pdf(1)))
    buffer = io.BytesIO()
    merged.save(buffer)
    doc = DocumentParser().parse(buffer.getvalue(), "mixed.pdf")
    assert "Terraform" in doc.text  # from the text layer
    assert found_keywords(doc.text) == set(KEYWORDS)  # from OCR
    assert len(ocr_spy) == 1


def test_real_ocr_end_to_end_analysis() -> None:
    """A scanned resume flows through the full analysis pipeline."""
    result = ResumeAnalyzer().analyze_files(
        encode(text_image(), "PNG"), DATA_DIR / "jobs" / "job_data_scientist.txt", "scan.png")
    assert {"Python", "Docker", "Kubernetes", "SQL", "AWS"} <= set(result.skills.matched)
    assert 0 < result.ats.overall <= 100


# --------------------------------------------------------------------------- #
# Limits with real OCR
# --------------------------------------------------------------------------- #
def test_real_page_limit_rejects_without_ocr(ocr_spy: list[tuple[int, int]]) -> None:
    """A 31-page PDF is rejected before any real OCR runs."""
    small = Image.new("L", (85, 110), "white")
    data = encode(small, "PDF", save_all=True, append_images=[small] * 30, resolution=10.0)
    started = time.perf_counter()
    with pytest.raises(DocumentLimitError):
        DocumentParser().parse(data, "big.pdf")
    assert ocr_spy == [] and time.perf_counter() - started < 5


def test_real_ocr_page_limit_rejects_without_ocr(ocr_spy: list[tuple[int, int]]) -> None:
    """16 scanned pages exceed the OCR-page limit and no OCR is attempted."""
    with pytest.raises(DocumentLimitError) as info:
        DocumentParser().parse(scanned_pdf(16), "scan.pdf")
    assert ocr_spy == []
    assert "scanned" in info.value.user_message


def test_real_pixel_budget_reduces_dpi(ocr_spy: list[tuple[int, int]]) -> None:
    """An oversized page is rendered below 200 DPI to fit the budget, then read."""
    limits = SecurityLimits(max_render_pixels=2_000_000)
    page = text_image(size=(2400, 2400), font_size=90)  # 12 x 12 in at 200 DPI = 5.8 MP
    text = PdfReader(limits=limits).read(encode(page, "PDF", resolution=200.0))
    (size,) = ocr_spy
    assert size[0] * size[1] <= limits.max_render_pixels
    assert len(found_keywords(text)) >= 3, text


def test_real_total_workload_limit(ocr_spy: list[tuple[int, int]]) -> None:
    """The total OCR area budget is enforced before real OCR starts."""
    limits = SecurityLimits(max_ocr_total_pixels=8_000_000)
    with pytest.raises(DocumentLimitError):
        PdfReader(limits=limits).read(scanned_pdf(3))
    assert ocr_spy == []


def test_real_image_pixel_limit() -> None:
    """Images above the decoded-pixel limit are rejected before OCR."""
    with pytest.raises(DocumentLimitError):
        ImageReader(limits=SecurityLimits(max_image_pixels=1_000_000)).read(
            encode(text_image(size=(1200, 1000)), "PNG"))


# --------------------------------------------------------------------------- #
# Timeouts and safe errors with real Tesseract
# --------------------------------------------------------------------------- #
def test_real_ocr_timeout_is_safe() -> None:
    """A Tesseract timeout becomes a safe, typed error."""
    # 1 ms: Tesseract cannot finish, so pytesseract's timeout always fires.
    reader = ImageReader(limits=SecurityLimits(ocr_timeout_seconds=0.001))  # type: ignore[arg-type]
    with pytest.raises(DocumentParsingError) as info:
        reader.read(encode(text_image(), "PNG"))
    assert info.value.user_message == OCR_FAILED_MESSAGE


def test_missing_language_data_is_safe() -> None:
    """Requesting a language that is not installed fails safely."""
    with pytest.raises(DocumentParsingError) as info:
        ImageReader(language="xyz").read(encode(text_image(), "PNG"))
    assert info.value.user_message == OCR_FAILED_MESSAGE
    assert "tessdata" not in info.value.user_message


def test_blank_scan_reports_no_text() -> None:
    """A blank page yields the safe 'no text' error, not garbage."""
    with pytest.raises(EmptyDocumentError) as info:
        DocumentParser().parse(encode(Image.new("RGB", (1700, 2200), "white"), "PNG"), "blank.png")
    assert info.value.user_message == "Text could not be extracted from this document."


def test_corrupt_image_never_reaches_tesseract(ocr_spy: list[tuple[int, int]]) -> None:
    """Corrupt image data is rejected before Tesseract is invoked."""
    with pytest.raises(DocumentParsingError):
        DocumentParser().parse(b"\x89PNG\r\n\x1a\n" + b"corrupt" * 50, "cv.png")
    assert ocr_spy == []
