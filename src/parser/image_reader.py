"""OCR reader for scanned resumes (JPG/PNG) using Pillow + Tesseract."""

from __future__ import annotations

import io
import math
from functools import lru_cache

import pytesseract
from PIL import Image, ImageOps

from src.config import DEFAULT_LIMITS, SecurityLimits
from src.parser import tesseract_locator
from src.parser.base_reader import BaseReader
from src.utils.errors import diagnostic_summary
from src.utils.exceptions import (
    DocumentLimitError,
    DocumentParsingError,
    OCRUnavailableError,
)
from src.utils.logger import get_logger

logger = get_logger(__name__)

#: Images narrower than this are upscaled; Tesseract is most accurate at ~300 DPI.
_MIN_OCR_WIDTH = 1600
#: Modes that carry transparency and must be flattened onto white first.
_ALPHA_MODES = frozenset({"RGBA", "LA", "PA", "RGBa", "La"})
#: 16/32-bit integer and float modes that need rescaling into 8-bit grayscale.
_WIDE_MODES = frozenset({"I", "I;16", "I;16L", "I;16B", "I;16N", "F"})

OCR_FAILED_MESSAGE = "Text could not be extracted from this document (OCR failed)."


@lru_cache(maxsize=1)
def is_tesseract_available() -> bool:
    """Return ``True`` when a Tesseract executable is found and runs.

    The executable is located by :func:`tesseract_locator.find_tesseract` and
    assigned to ``pytesseract.pytesseract.tesseract_cmd``, which pytesseract
    uses for both this version check and every OCR call, so availability and
    OCR always use the same binary. The result is cached per process.
    """
    executable = tesseract_locator.find_tesseract()
    if executable is None:
        return False
    pytesseract.pytesseract.tesseract_cmd = str(executable)
    try:
        pytesseract.get_tesseract_version()
        return True
    except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError, OSError):
        logger.warning("Tesseract executable found but failed to run")
        return False


class ImageReader(BaseReader):
    """Run OCR on raster images after light preprocessing."""

    extensions = (".jpg", ".jpeg", ".png")
    user_error_message = ("The uploaded image could not be read. "
                          "Please check that it is a valid JPG or PNG file.")

    def __init__(self, language: str = "eng", config: str = "--oem 3 --psm 6",
                 limits: SecurityLimits | None = None) -> None:
        """Create an OCR reader.

        Args:
            language: Tesseract language code.
            config: Extra Tesseract CLI flags (OCR engine / page segmentation).
            limits: Resource limits (defaults to :data:`src.config.DEFAULT_LIMITS`).
        """
        self.language = language
        self.config = config
        self.limits = limits or DEFAULT_LIMITS

    def check_dimensions(self, width: int, height: int) -> None:
        """Reject images whose decoded size exceeds the configured limits.

        Raises:
            DocumentLimitError: If the pixel count or a side is too large.
        """
        if width * height > self.limits.max_image_pixels or max(width, height) > self.limits.max_image_side:
            raise DocumentLimitError(
                f"Image {width}x{height} exceeds limits",
                user_message=(f"This image is too large to process (maximum "
                              f"{self.limits.max_image_pixels / 1_000_000:.0f} megapixels)."),
            )

    def _extract_text(self, data: bytes) -> str:
        """Validate the image header, decode it and return the OCR'd text."""
        try:
            image = Image.open(io.BytesIO(data))  # reads the header only
        except Image.DecompressionBombError as exc:
            raise DocumentLimitError("Pillow decompression-bomb guard triggered",
                                     user_message="This image is too large to process.") from exc
        with image:
            self.check_dimensions(*image.size)  # before any pixel data is decoded
            image.load()  # corrupt or truncated data fails here (wrapped by BaseReader)
            return self.ocr_image(image)

    def ocr_image(self, image: Image.Image, max_pixels: int | None = None) -> str:
        """Run Tesseract on a Pillow image.

        Args:
            image: Any Pillow image (RGB, RGBA, palette, CMYK, 16-bit, ...).
            max_pixels: Upper bound for the preprocessed image (defaults to
                ``limits.max_image_pixels``); PDF pages pass their render budget.

        Returns:
            Raw OCR text.

        Raises:
            OCRUnavailableError: If Tesseract is not installed.
            DocumentParsingError: If Tesseract fails or times out.
        """
        if not is_tesseract_available():
            raise OCRUnavailableError(
                "Tesseract OCR is not installed. Install it to read scanned "
                "documents (macOS: `brew install tesseract`, Ubuntu: "
                "`sudo apt install tesseract-ocr`, Windows: UB-Mannheim installer)."
            )
        prepared = self.preprocess(image, self.limits, max_pixels)
        logger.debug("Running OCR on %sx%s image", *prepared.size)
        try:
            return pytesseract.image_to_string(prepared, lang=self.language, config=self.config,
                                               timeout=self.limits.ocr_timeout_seconds)
        except (pytesseract.TesseractError, RuntimeError, OSError) as exc:  # RuntimeError = timeout
            logger.warning("ocr_failed error=%s", diagnostic_summary(exc))
            raise DocumentParsingError(f"OCR failed with {type(exc).__name__}",
                                       user_message=OCR_FAILED_MESSAGE) from exc
        finally:
            if prepared is not image:
                prepared.close()

    @staticmethod
    def preprocess(image: Image.Image, limits: SecurityLimits | None = None,
                   max_pixels: int | None = None) -> Image.Image:
        """Convert to 8-bit grayscale, auto-contrast and (boundedly) upscale.

        Every colour mode is reduced to a single grayscale copy as early as
        possible to avoid holding several full-resolution copies in memory.
        Upscaling is capped both by a factor and by the decoded-pixel limit.
        """
        limits = limits or DEFAULT_LIMITS
        pixel_cap = min(max_pixels or limits.max_image_pixels, limits.max_image_pixels)
        image = ImageOps.exif_transpose(image) or image
        if image.mode in _ALPHA_MODES or (image.mode == "P" and "transparency" in image.info):
            rgba = image.convert("RGBA")
            flattened = Image.new("RGBA", rgba.size, "white")
            flattened.alpha_composite(rgba)
            gray = flattened.convert("L")
        elif image.mode in _WIDE_MODES:
            gray = image.convert("I").point(lambda value: value * (1 / 256)).convert("L")
        else:
            gray = image.convert("L")  # RGB, CMYK, 1, P, L, YCbCr, ...
        gray = ImageOps.autocontrast(gray)
        if gray.width < _MIN_OCR_WIDTH:
            area = gray.width * gray.height
            scale = min(_MIN_OCR_WIDTH / gray.width, limits.max_ocr_upscale,
                        math.sqrt(pixel_cap / area))
            if scale > 1:
                size = (int(gray.width * scale), int(gray.height * scale))
                gray = gray.resize(size, Image.Resampling.LANCZOS)
        return gray
