"""PDF reader using pdfplumber, with bounded OCR fallback for scanned pages.

Resource policy (all limits come from :class:`src.config.SecurityLimits`):

1. Documents with more than ``max_pdf_pages`` pages are rejected before any
   page content is processed.
2. A first, sequential pass extracts each page's text layer and finds pages
   that need OCR. Page caches are released as soon as a page is done.
3. Before any OCR starts, the document is rejected if it has more than
   ``max_ocr_pages`` scanned pages, if a page cannot be rendered within
   ``max_render_pixels`` at ``min_ocr_dpi`` or more, or if the total rendered
   area would exceed ``max_ocr_total_pixels``.
4. Scanned pages are then rendered and OCR'd one at a time at ``ocr_dpi`` (or
   lower for oversized pages), and each image is closed immediately.
"""

from __future__ import annotations

import io
import math

import pdfplumber
from pdfplumber.page import Page

from src.config import DEFAULT_LIMITS, SecurityLimits
from src.parser.base_reader import BaseReader
from src.parser.image_reader import ImageReader, is_tesseract_available
from src.utils.exceptions import DocumentLimitError, OCRUnavailableError
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _release(page: Page) -> None:
    """Free pdfplumber's cached objects for a processed page."""
    close = getattr(page, "close", None)
    if callable(close):
        close()


class PdfReader(BaseReader):
    """Extract text from digital PDFs; OCR pages that contain no text layer."""

    extensions = (".pdf",)
    user_error_message = "The uploaded PDF could not be read. Please check that it is a valid PDF."

    def __init__(
        self,
        ocr_reader: ImageReader | None = None,
        min_chars_per_page: int = 20,
        ocr_resolution: int | None = None,
        limits: SecurityLimits | None = None,
    ) -> None:
        """Create a PDF reader.

        Args:
            ocr_reader: Reader used for OCR fallback.
            min_chars_per_page: Pages with fewer characters are treated as scanned.
            ocr_resolution: Rendering DPI for OCR (defaults to ``limits.ocr_dpi``).
            limits: Resource limits (defaults to :data:`src.config.DEFAULT_LIMITS`).
        """
        self.limits = limits or DEFAULT_LIMITS
        self.ocr_reader = ocr_reader or ImageReader(limits=self.limits)
        self.min_chars_per_page = min_chars_per_page
        self.ocr_resolution = min(ocr_resolution or self.limits.ocr_dpi, self.limits.ocr_dpi)

    def _extract_text(self, data: bytes) -> str:
        """Return text for every page, OCR-ing pages without a text layer."""
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            page_count = len(pdf.pages)
            if page_count > self.limits.max_pdf_pages:
                raise DocumentLimitError(
                    f"PDF has {page_count} pages",
                    user_message=(f"This document has {page_count} pages; the maximum allowed "
                                  f"is {self.limits.max_pdf_pages}."))

            texts: list[str] = []
            scanned: list[int] = []
            for index, page in enumerate(pdf.pages):
                text = page.extract_text(x_tolerance=1.5, y_tolerance=3) or ""
                texts.append(text)
                if len(text.strip()) < self.min_chars_per_page:
                    scanned.append(index)
                _release(page)

            if scanned:
                self._ocr_pages(pdf.pages, scanned, texts)
        return "\n".join(texts)

    def _ocr_pages(self, pages: list[Page], scanned: list[int], texts: list[str]) -> None:
        """Validate the OCR workload, then OCR scanned pages one at a time."""
        if len(scanned) > self.limits.max_ocr_pages:
            raise DocumentLimitError(
                f"PDF has {len(scanned)} scanned pages",
                user_message=(f"This document has {len(scanned)} scanned pages that need OCR; "
                              f"the maximum allowed is {self.limits.max_ocr_pages}."))
        if not is_tesseract_available():
            if any(text.strip() for text in texts):
                logger.warning("%d page(s) need OCR but Tesseract is not installed; "
                               "using text pages only", len(scanned))
                return
            raise OCRUnavailableError("Scanned PDF and Tesseract is not installed")

        plan = [(index, self._render_dpi(pages[index])) for index in scanned]
        total = sum(self._pixels(pages[index], dpi) for index, dpi in plan)
        if total > self.limits.max_ocr_total_pixels:
            raise DocumentLimitError(
                f"OCR workload {total} px exceeds {self.limits.max_ocr_total_pixels}",
                user_message="This document needs too much OCR work to process. "
                             "Please upload a text-based PDF or fewer scanned pages.")

        for index, dpi in plan:
            page = pages[index]
            logger.info("Page %d has no text layer; running OCR at %d DPI", index + 1, dpi)
            image = page.to_image(resolution=dpi).original
            try:
                texts[index] = (self.ocr_reader.ocr_image(image, max_pixels=self.limits.max_render_pixels)
                                or texts[index])
            finally:
                image.close()
                _release(page)

    def _render_dpi(self, page: Page) -> int:
        """DPI for rendering ``page``: ``ocr_dpi``, lowered to fit the pixel budget.

        Raises:
            DocumentLimitError: If even ``min_ocr_dpi`` would exceed the budget.
        """
        area_sq_in = (float(page.width) / 72) * (float(page.height) / 72)
        fitting = math.floor(math.sqrt(self.limits.max_render_pixels / area_sq_in)) if area_sq_in else 0
        dpi = min(self.ocr_resolution, fitting)
        if dpi < self.limits.min_ocr_dpi:
            raise DocumentLimitError(
                f"Page of {area_sq_in:.0f} sq in cannot be rendered within budget",
                user_message="A page in this document is too large to process.")
        return dpi

    @staticmethod
    def _pixels(page: Page, dpi: int) -> int:
        """Pixel count of ``page`` rendered at ``dpi`` (rounded up)."""
        return math.ceil(float(page.width) / 72 * dpi) * math.ceil(float(page.height) / 72 * dpi)
