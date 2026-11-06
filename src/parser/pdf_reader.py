"""PDF reader using pdfplumber, with automatic OCR fallback for scanned PDFs."""

from __future__ import annotations

import io

import pdfplumber

from src.parser.base_reader import BaseReader
from src.parser.image_reader import ImageReader, is_tesseract_available
from src.utils.logger import get_logger

logger = get_logger(__name__)


class PdfReader(BaseReader):
    """Extract text from digital PDFs; OCR pages that contain no text layer."""

    extensions = (".pdf",)

    def __init__(
        self,
        ocr_reader: ImageReader | None = None,
        min_chars_per_page: int = 20,
        ocr_resolution: int = 300,
    ) -> None:
        """Create a PDF reader.

        Args:
            ocr_reader: Reader used for OCR fallback (created lazily if ``None``).
            min_chars_per_page: Pages with fewer characters are treated as scanned.
            ocr_resolution: DPI used when rasterising pages for OCR.
        """
        self.ocr_reader = ocr_reader or ImageReader()
        self.min_chars_per_page = min_chars_per_page
        self.ocr_resolution = ocr_resolution

    def _extract_text(self, data: bytes) -> str:
        """Return text for every page, OCR-ing pages without a text layer."""
        pages_text: list[str] = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for number, page in enumerate(pdf.pages, start=1):
                text = page.extract_text(x_tolerance=1.5, y_tolerance=3) or ""
                if len(text.strip()) < self.min_chars_per_page:
                    text = self._ocr_page(page, number) or text
                pages_text.append(text)
        return "\n".join(pages_text)

    def _ocr_page(self, page: "pdfplumber.page.Page", number: int) -> str:
        """Rasterise a page and OCR it, returning ``""`` when OCR is unavailable."""
        if not is_tesseract_available():
            logger.warning("Page %d looks scanned but Tesseract is not installed", number)
            return ""
        logger.info("Page %d has no text layer; running OCR", number)
        image = page.to_image(resolution=self.ocr_resolution).original
        return self.ocr_reader.ocr_image(image)
