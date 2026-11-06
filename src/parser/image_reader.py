"""OCR reader for scanned resumes (JPG/PNG) using Pillow + Tesseract."""

from __future__ import annotations

import io
from functools import lru_cache

import pytesseract
from PIL import Image, ImageOps

from src.parser.base_reader import BaseReader
from src.utils.exceptions import OCRUnavailableError
from src.utils.logger import get_logger

logger = get_logger(__name__)

#: Images narrower than this are upscaled; Tesseract is most accurate at ~300 DPI.
_MIN_OCR_WIDTH = 1600


@lru_cache(maxsize=1)
def is_tesseract_available() -> bool:
    """Return ``True`` when the Tesseract OCR binary can be executed."""
    try:
        pytesseract.get_tesseract_version()
        return True
    except (pytesseract.TesseractNotFoundError, OSError):
        return False


class ImageReader(BaseReader):
    """Run OCR on raster images after light preprocessing."""

    extensions = (".jpg", ".jpeg", ".png")

    def __init__(self, language: str = "eng", config: str = "--oem 3 --psm 6") -> None:
        """Create an OCR reader.

        Args:
            language: Tesseract language code.
            config: Extra Tesseract CLI flags (OCR engine / page segmentation).
        """
        self.language = language
        self.config = config

    def _extract_text(self, data: bytes) -> str:
        """Decode the image and return the OCR'd text."""
        with Image.open(io.BytesIO(data)) as image:
            return self.ocr_image(image)

    def ocr_image(self, image: Image.Image) -> str:
        """Run Tesseract on a Pillow image.

        Args:
            image: Any Pillow image (RGB, RGBA, palette, ...).

        Returns:
            Raw OCR text.

        Raises:
            OCRUnavailableError: If Tesseract is not installed.
        """
        if not is_tesseract_available():
            raise OCRUnavailableError(
                "Tesseract OCR is not installed. Install it to read scanned "
                "documents (macOS: `brew install tesseract`, Ubuntu: "
                "`sudo apt install tesseract-ocr`, Windows: UB-Mannheim installer)."
            )
        prepared = self.preprocess(image)
        logger.debug("Running OCR on %sx%s image", *prepared.size)
        return pytesseract.image_to_string(prepared, lang=self.language, config=self.config)

    @staticmethod
    def preprocess(image: Image.Image) -> Image.Image:
        """Grayscale, auto-contrast and upscale an image to improve OCR accuracy."""
        image = ImageOps.exif_transpose(image)
        if image.mode in ("RGBA", "LA", "P"):
            background = Image.new("RGB", image.size, "white")
            rgba = image.convert("RGBA")
            background.paste(rgba, mask=rgba.split()[-1])
            image = background
        gray = ImageOps.autocontrast(image.convert("L"))
        if gray.width < _MIN_OCR_WIDTH:
            scale = _MIN_OCR_WIDTH / gray.width
            gray = gray.resize((int(gray.width * scale), int(gray.height * scale)), Image.LANCZOS)
        return gray
