"""Tests for the universal document parser."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from docx import Document
from PIL import Image

from src.parser import DocumentParser, build_job_parser
from src.parser.image_reader import ImageReader, is_tesseract_available
from src.parser.txt_reader import TxtReader
from src.utils.exceptions import (
    EmptyDocumentError,
    OCRUnavailableError,
    UnsupportedFileTypeError,
)


@pytest.fixture()
def parser() -> DocumentParser:
    """A parser accepting every resume format."""
    return DocumentParser()


def test_parses_txt_sample(parser: DocumentParser, resume_dir: Path) -> None:
    """Plain-text samples parse and keep their content."""
    doc = parser.parse(resume_dir / "resume_data_scientist.txt")
    assert doc.file_type == ".txt"
    assert "Data Scientist" in doc.text
    assert doc.word_count > 100


def test_parses_docx_including_tables(parser: DocumentParser, resume_dir: Path) -> None:
    """DOCX parsing extracts paragraphs and the contact table."""
    doc = parser.parse(resume_dir / "resume_web_developer.docx")
    assert doc.file_type == ".docx"
    assert "priya.sharma@example.com" in doc.text  # stored in a table cell
    assert "React" in doc.text


def test_parses_pdf_text_layer(parser: DocumentParser, resume_dir: Path) -> None:
    """Digital PDFs are read through pdfplumber."""
    doc = parser.parse(resume_dir / "resume_ml_engineer.pdf")
    assert doc.file_type == ".pdf"
    assert "Kubernetes" in doc.text


def test_accepts_bytes_and_file_objects(parser: DocumentParser, resume_dir: Path) -> None:
    """Raw bytes and file-like objects (e.g. Streamlit uploads) are supported."""
    data = (resume_dir / "resume_ml_engineer.pdf").read_bytes()
    assert parser.parse(data, "cv.pdf").text == parser.parse(io.BytesIO(data), "cv.pdf").text


def test_magic_bytes_override_wrong_extension(parser: DocumentParser, resume_dir: Path) -> None:
    """A PDF uploaded with a .txt name is still parsed as a PDF."""
    data = (resume_dir / "resume_ml_engineer.pdf").read_bytes()
    doc = parser.parse(data, "mislabelled.txt")
    assert doc.file_type == ".pdf"


def test_rejects_unsupported_extension(parser: DocumentParser) -> None:
    """Unknown formats raise a clear error."""
    with pytest.raises(UnsupportedFileTypeError):
        parser.parse(b"{\\rtf1 hello}", "resume.rtf")


def test_job_parser_rejects_images() -> None:
    """Job descriptions may not be images."""
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(buffer, format="PNG")
    with pytest.raises(UnsupportedFileTypeError):
        build_job_parser().parse(buffer.getvalue(), "job.png")


def test_empty_inputs_raise(parser: DocumentParser) -> None:
    """Empty files and blank pasted text are rejected."""
    with pytest.raises(EmptyDocumentError):
        parser.parse(b"", "empty.txt")
    with pytest.raises(EmptyDocumentError):
        parser.parse(b"   \n\t ", "blank.txt")
    with pytest.raises(EmptyDocumentError):
        DocumentParser.parse_text("   ")


def test_txt_reader_handles_encodings() -> None:
    """UTF-16 (with BOM) and cp1252 encoded files decode correctly."""
    reader = TxtReader()
    assert reader.read("Café résumé".encode("utf-16")) == "Café résumé"
    assert reader.read("naïve “quotes”".encode("cp1252")) == 'naïve "quotes"'


def test_docx_reader_round_trip(parser: DocumentParser, tmp_path: Path) -> None:
    """A freshly written DOCX is parsed back to its text."""
    document = Document()
    document.add_paragraph("Python developer with Docker experience")
    path = tmp_path / "cv.docx"
    document.save(path)
    # Phase 4: paths are only read from approved roots; tmp_path is a test-fixture root.
    fixture_parser = DocumentParser(allowed_roots=(tmp_path,))
    assert fixture_parser.parse(path).text == "Python developer with Docker experience"


def test_image_preprocessing_upscales_and_grayscales() -> None:
    """OCR preprocessing converts to grayscale and upscales small images."""
    image = Image.new("RGBA", (400, 200), (255, 255, 255, 0))
    prepared = ImageReader.preprocess(image)
    assert prepared.mode == "L"
    assert prepared.width >= 1600


@pytest.mark.skipif(is_tesseract_available(), reason="Tesseract installed")
def test_image_without_tesseract_raises_helpful_error(parser: DocumentParser, resume_dir: Path) -> None:
    """Without Tesseract, image parsing explains how to install it."""
    with pytest.raises(OCRUnavailableError, match="Tesseract"):
        parser.parse(resume_dir / "resume_fresher.png")


@pytest.mark.skipif(not is_tesseract_available(), reason="Tesseract not installed")
def test_ocr_reads_sample_image(parser: DocumentParser, resume_dir: Path) -> None:
    """OCR extracts recognisable text from the scanned sample."""
    doc = parser.parse(resume_dir / "resume_fresher.png")
    assert "python" in doc.text.lower()
