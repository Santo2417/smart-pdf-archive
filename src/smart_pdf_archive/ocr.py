"""Bounded local OCR adapter. OCR text is returned only for immediate use."""

from __future__ import annotations

import math
from dataclasses import dataclass
import time
from typing import Callable

OCR_LANGUAGES = "ind+eng"
OCR_DPI = 150
MAX_OCR_DIMENSION_PX = 4096
MAX_OCR_PIXELS = 12_000_000
OCR_PAGE_TIMEOUT_SECONDS = 30
OCR_DOCUMENT_TIMEOUT_SECONDS = 15 * 60


class OCRErrorCode:
    DEPENDENCY_MISSING = "ocr_dependency_missing"
    TESSERACT_MISSING = "tesseract_missing"
    LANGUAGE_DATA_MISSING = "ocr_language_data_missing"
    RENDER_LIMIT_EXCEEDED = "ocr_render_limit_exceeded"
    PAGE_TIMEOUT = "ocr_page_timeout"
    OCR_BUDGET_EXCEEDED = "ocr_budget_exceeded"
    FAILED = "ocr_failed"


class OCRError(Exception):
    """Safe OCR failure with a stable code and no document details."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code.replace("_", " "))


@dataclass(frozen=True)
class OCRText:
    """Short-lived OCR output for the metadata extractor; never persisted."""

    text: str
    line_confidences: tuple[tuple[str, float], ...]


def ensure_ocr_available() -> None:
    try:
        import pytesseract
        from PIL import Image  # noqa: F401
        import fitz  # noqa: F401
    except ImportError:
        raise OCRError(OCRErrorCode.DEPENDENCY_MISSING) from None
    try:
        languages = set(pytesseract.get_languages(config=""))
    except Exception:
        raise OCRError(OCRErrorCode.TESSERACT_MISSING) from None
    if not {"ind", "eng"}.issubset(languages):
        raise OCRError(OCRErrorCode.LANGUAGE_DATA_MISSING)


def _image_bounds(page: object) -> tuple[int, int]:
    rect = page.rect
    width = math.ceil(float(rect.width) * OCR_DPI / 72)
    height = math.ceil(float(rect.height) * OCR_DPI / 72)
    if (
        width <= 0
        or height <= 0
        or width > MAX_OCR_DIMENSION_PX
        or height > MAX_OCR_DIMENSION_PX
        or width * height > MAX_OCR_PIXELS
    ):
        raise OCRError(OCRErrorCode.RENDER_LIMIT_EXCEEDED)
    return width, height


def recognize_page(
    page: object,
    *,
    timeout_seconds: float = OCR_PAGE_TIMEOUT_SECONDS,
    document_deadline: float | None = None,
    page_deadline: float | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> OCRText:
    """Render one bounded page and OCR locally with both approved languages.

    Raster allocation is bounded before rendering and checked again afterward.
    PyMuPDF rendering is synchronous and exposes no safe cancellation hook here;
    deadlines prevent starting OCR afterward but cannot interrupt a stuck render.
    The page pixmap and Pillow image share the grayscale buffer where supported.
    """
    _image_bounds(page)
    if page_deadline is None:
        page_deadline = clock() + min(
            float(timeout_seconds), OCR_PAGE_TIMEOUT_SECONDS
        )
    try:
        import fitz
        import pytesseract
        from PIL import Image
        from pytesseract import Output
    except ImportError:
        raise OCRError(OCRErrorCode.DEPENDENCY_MISSING) from None

    image = None
    pixmap = None
    try:
        _raise_if_deadline_expired(document_deadline, page_deadline, clock)
        pixmap = page.get_pixmap(dpi=OCR_DPI, colorspace=fitz.csGRAY, alpha=False)
        _raise_if_deadline_expired(document_deadline, page_deadline, clock)
        if (
            pixmap.width > MAX_OCR_DIMENSION_PX
            or pixmap.height > MAX_OCR_DIMENSION_PX
            or pixmap.width * pixmap.height > MAX_OCR_PIXELS
        ):
            raise OCRError(OCRErrorCode.RENDER_LIMIT_EXCEEDED)
        image = Image.frombuffer(
            "L",
            (pixmap.width, pixmap.height),
            pixmap.samples_mv,
            "raw",
            "L",
            0,
            1,
        )
        _raise_if_deadline_expired(document_deadline, page_deadline, clock)
        remaining = min(
            page_deadline - clock(),
            document_deadline - clock() if document_deadline is not None else float("inf"),
        )
        if remaining <= 0:
            raise OCRError(OCRErrorCode.PAGE_TIMEOUT)
        data = pytesseract.image_to_data(
            image,
            lang=OCR_LANGUAGES,
            output_type=Output.DICT,
            timeout=min(
                OCR_PAGE_TIMEOUT_SECONDS,
                float(timeout_seconds),
                remaining,
            ),
        )
        _raise_if_deadline_expired(document_deadline, page_deadline, clock)
        words: dict[tuple[int, int, int], list[str]] = {}
        confidences: dict[tuple[int, int, int], list[float]] = {}
        for i, word in enumerate(data.get("text", [])):
            word = str(word).strip()
            if not word:
                continue
            key = (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i]))
            words.setdefault(key, []).append(word)
            try:
                conf = float(data["conf"][i]) / 100
                if conf >= 0:
                    confidences.setdefault(key, []).append(conf)
            except (TypeError, ValueError, KeyError):
                pass
        lines = [" ".join(words[key]) for key in sorted(words)]
        line_confidences = tuple(
            (" ".join(words[key]), sum(confidences.get(key, [0.5])) / len(confidences.get(key, [0.5])))
            for key in sorted(words)
        )
        return OCRText("\n".join(lines), line_confidences)
    except OCRError:
        raise
    except RuntimeError as error:
        # pytesseract uses RuntimeError for its bounded timeout.
        if "timeout" in str(error).lower():
            raise OCRError(OCRErrorCode.PAGE_TIMEOUT) from None
        raise OCRError(OCRErrorCode.FAILED) from None
    except Exception:
        raise OCRError(OCRErrorCode.FAILED) from None
    finally:
        if image is not None:
            try:
                image.close()
            except Exception:
                pass
        pixmap = None


def _raise_if_deadline_expired(
    document_deadline: float | None,
    page_deadline: float,
    clock: Callable[[], float],
) -> None:
    now = clock()
    if document_deadline is not None and now >= document_deadline:
        raise OCRError(OCRErrorCode.OCR_BUDGET_EXCEEDED)
    if now >= page_deadline:
        raise OCRError(OCRErrorCode.PAGE_TIMEOUT)
