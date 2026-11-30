"""Transient page text/OCR processing that returns metadata only."""

from __future__ import annotations

import math
import time
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from numbers import Real
from pathlib import Path
from typing import Callable

from smart_pdf_archive.config import DEFAULT_SETTINGS, Settings
from smart_pdf_archive.metadata import (
    MetadataCandidate,
    MetadataSource,
    candidates_from_pdf_metadata,
    candidates_from_text,
)
from smart_pdf_archive.ocr import (
    OCR_DOCUMENT_TIMEOUT_SECONDS,
    OCR_PAGE_TIMEOUT_SECONDS,
    OCRError,
    OCRErrorCode,
    ensure_ocr_available,
    recognize_page,
)
from smart_pdf_archive.pdf_intake import (
    PDFIntakeError,
    PDFIntakeErrorCode,
    open_validated_pdf,
)

MIN_ALPHANUMERIC_CHARACTERS = 40
MIN_ALPHANUMERIC_RATIO = 0.50
MIN_PRINTABLE_RATIO = 0.98
MAX_REPLACEMENT_CONTROL_RATIO = 0.01
_LAYOUT_CONTROLS = frozenset("\t\r\n\f")


class PageProcessingStatus(str, Enum):
    EMBEDDED_TEXT = "embedded_text"
    OCR = "ocr"
    OCR_FAILED = "ocr_failed"
    PROCESSING_FAILED = "processing_failed"
    OCR_BUDGET_EXCEEDED = "ocr_budget_exceeded"


class ProcessingStatus(str, Enum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    OCR_BUDGET_EXCEEDED = "ocr_budget_exceeded"


@dataclass(frozen=True)
class TextQuality:
    alphanumeric_count: int
    alphanumeric_ratio: float
    printable_ratio: float
    replacement_control_ratio: float
    usable: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class PageProcessing:
    page_number: int
    status: PageProcessingStatus
    quality: TextQuality | None
    error_code: str | None = None


@dataclass(frozen=True)
class ProcessingResult:
    file_size_bytes: int
    page_count: int
    status: ProcessingStatus
    candidates: tuple[MetadataCandidate, ...]
    pages: tuple[PageProcessing, ...]


def assess_text_quality(text: str) -> TextQuality:
    """Assess text suitability without retaining it in a result or log."""
    alphanumeric_denominator = len(text)
    assessed_characters = [
        character for character in text if character not in _LAYOUT_CONTROLS
    ]
    printable_control_denominator = len(assessed_characters)
    alnum = sum(character.isalnum() for character in text)
    printable = sum(character.isprintable() for character in assessed_characters)
    bad = sum(
        character == "\ufffd" or unicodedata.category(character) == "Cc"
        for character in assessed_characters
    )
    alnum_ratio = alnum / alphanumeric_denominator if alphanumeric_denominator else 0.0
    printable_ratio = (
        printable / printable_control_denominator
        if printable_control_denominator
        else 0.0
    )
    bad_ratio = (
        bad / printable_control_denominator
        if printable_control_denominator
        else 0.0
    )
    reasons: list[str] = []
    if alnum < MIN_ALPHANUMERIC_CHARACTERS:
        reasons.append("too_few_alphanumeric_characters")
    if alnum_ratio < MIN_ALPHANUMERIC_RATIO:
        reasons.append("low_alphanumeric_ratio")
    if printable_ratio < MIN_PRINTABLE_RATIO:
        reasons.append("low_printable_ratio")
    if bad_ratio > MAX_REPLACEMENT_CONTROL_RATIO:
        reasons.append("replacement_or_control_characters")
    return TextQuality(
        alnum,
        alnum_ratio,
        printable_ratio,
        bad_ratio,
        bool(text) and not reasons,
        tuple(reasons),
    )


def process_pdf_for_metadata(
    source_path: str | Path,
    settings: Settings = DEFAULT_SETTINGS,
    *,
    document_timeout_seconds: Real | Decimal = OCR_DOCUMENT_TIMEOUT_SECONDS,
    clock: Callable[[], float] = time.monotonic,
) -> ProcessingResult:
    """Extract candidate metadata from a validated byte snapshot.

    Full page text and OCR output exist only in local variables and are never
    included in results, logs, or persisted data. OCR is attempted only for
    pages with absent or unusable embedded text.

    ``document_timeout_seconds`` must be a finite, positive ``numbers.Real`` or
    ``Decimal`` value (booleans and strings are not accepted). Invalid values
    raise ``ValueError`` before the PDF is opened or OCR starts.
    """
    if isinstance(document_timeout_seconds, bool) or not isinstance(
        document_timeout_seconds, (Real, Decimal)
    ):
        raise ValueError("document_timeout_seconds must be a finite positive number")
    try:
        timeout = float(document_timeout_seconds)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(
            "document_timeout_seconds must be a finite positive number"
        ) from error
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("document_timeout_seconds must be a finite positive number")
    deadline = clock() + min(timeout, OCR_DOCUMENT_TIMEOUT_SECONDS)
    candidates: list[MetadataCandidate] = []
    pages: list[PageProcessing] = []
    partial = False
    try:
        with open_validated_pdf(source_path, settings) as validated:
            document = validated.document
            candidates.extend(candidates_from_pdf_metadata(document.metadata))
            for index in range(validated.page_count):
                page_number = index + 1
                if clock() >= deadline:
                    _append_budget_status(pages, index, validated.page_count)
                    partial = True
                    break
                try:
                    page = document.load_page(index)
                    text = page.get_text("text", sort=True)
                    if clock() >= deadline:
                        _append_budget_status(pages, index, validated.page_count)
                        partial = True
                        break
                    quality = assess_text_quality(text)
                    if quality.usable:
                        page_candidates = candidates_from_text(
                            text,
                            source=MetadataSource.EMBEDDED_TEXT,
                            page_number=page_number,
                        )
                        if clock() >= deadline:
                            _append_budget_status(pages, index, validated.page_count)
                            partial = True
                            break
                        candidates.extend(page_candidates)
                        pages.append(PageProcessing(page_number, PageProcessingStatus.EMBEDDED_TEXT, quality))
                        del text
                        continue
                    page_deadline = min(
                        deadline,
                        clock() + OCR_PAGE_TIMEOUT_SECONDS,
                    )
                    ensure_ocr_available()
                    remaining = deadline - clock()
                    if remaining <= 0:
                        raise OCRError(OCRErrorCode.OCR_BUDGET_EXCEEDED)
                    page_remaining = page_deadline - clock()
                    if page_remaining <= 0:
                        raise OCRError(OCRErrorCode.PAGE_TIMEOUT)
                    ocr_text = recognize_page(
                        page,
                        timeout_seconds=min(
                            OCR_PAGE_TIMEOUT_SECONDS,
                            remaining,
                            page_remaining,
                        ),
                        document_deadline=deadline,
                        page_deadline=page_deadline,
                        clock=clock,
                    )
                    if clock() >= deadline:
                        raise OCRError(OCRErrorCode.OCR_BUDGET_EXCEEDED)
                    if clock() >= page_deadline:
                        raise OCRError(OCRErrorCode.PAGE_TIMEOUT)
                    page_candidates = candidates_from_text(
                        ocr_text.text,
                        source=MetadataSource.OCR,
                        page_number=page_number,
                        line_confidences=ocr_text.line_confidences,
                    )
                    if clock() >= deadline:
                        raise OCRError(OCRErrorCode.OCR_BUDGET_EXCEEDED)
                    candidates.extend(page_candidates)
                    pages.append(PageProcessing(page_number, PageProcessingStatus.OCR, quality))
                    del ocr_text
                    del text
                except OCRError as error:
                    if error.code == OCRErrorCode.OCR_BUDGET_EXCEEDED:
                        _append_budget_status(pages, index, validated.page_count)
                        partial = True
                        break
                    pages.append(PageProcessing(page_number, PageProcessingStatus.OCR_FAILED, None, error.code))
                    partial = True
                except Exception:
                    # Do not expose parser details, paths, or extracted values.
                    pages.append(PageProcessing(page_number, PageProcessingStatus.PROCESSING_FAILED, None, "page_processing_failed"))
                    partial = True
                finally:
                    if "text" in locals():
                        del text
                    if "ocr_text" in locals():
                        del ocr_text
    except PDFIntakeError:
        raise
    except Exception:
        raise PDFIntakeError(PDFIntakeErrorCode.PROCESSING_FAILED) from None

    return ProcessingResult(
        file_size_bytes=validated.file_size_bytes,
        page_count=validated.page_count,
        status=(
            ProcessingStatus.OCR_BUDGET_EXCEEDED
            if any(page.status is PageProcessingStatus.OCR_BUDGET_EXCEEDED for page in pages)
            else ProcessingStatus.PARTIAL if partial else ProcessingStatus.COMPLETE
        ),
        candidates=tuple(candidates),
        pages=tuple(pages),
    )


def _append_budget_status(
    pages: list[PageProcessing], start_index: int, page_count: int
) -> None:
    """Mark the current and unprocessed pages without further document work."""
    for index in range(start_index, page_count):
        pages.append(
            PageProcessing(
                index + 1,
                PageProcessingStatus.OCR_BUDGET_EXCEEDED,
                None,
                OCRErrorCode.OCR_BUDGET_EXCEEDED,
            )
        )
