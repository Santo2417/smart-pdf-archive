"""Transient metadata candidate extraction with explicit provenance."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class MetadataField(str, Enum):
    TITLE = "title"
    DOCUMENT_NUMBER = "document_number"
    DOCUMENT_DATE = "document_date"
    CATEGORY = "category"
    INSTITUTION = "institution"
    AUTHOR = "author"


# Conservative metadata-sized limits, measured after surrounding whitespace is
# stripped. Overlong values are discarded whole; they are never truncated.
MAX_CANDIDATE_LENGTHS: dict[MetadataField, int] = {
    MetadataField.DOCUMENT_NUMBER: 128,
    MetadataField.DOCUMENT_DATE: 64,
    MetadataField.TITLE: 512,
    MetadataField.CATEGORY: 128,
    MetadataField.INSTITUTION: 256,
    MetadataField.AUTHOR: 256,
}


class MetadataSource(str, Enum):
    PDF_METADATA = "pdf_metadata"
    EMBEDDED_TEXT = "embedded_text"
    OCR = "ocr"


class VerificationStatus(str, Enum):
    UNVERIFIED = "unverified"


@dataclass(frozen=True)
class MetadataCandidate:
    """One non-authoritative value and its source evidence."""

    field: MetadataField
    value: str
    source: MetadataSource
    page_number: int | None
    confidence: float
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED

    def __post_init__(self) -> None:
        """Enforce candidate size limits for every construction path."""
        if not isinstance(self.value, str):
            raise ValueError("metadata candidate value must be a string")
        try:
            limit = MAX_CANDIDATE_LENGTHS[self.field]
        except (KeyError, TypeError) as error:
            raise ValueError("metadata candidate field is invalid") from error
        if len(self.value) > limit:
            raise ValueError("metadata candidate value exceeds the field length limit")


_LABELS: tuple[tuple[MetadataField, re.Pattern[str]], ...] = (
    (MetadataField.DOCUMENT_NUMBER, re.compile(r"^(?:nomor dokumen|document number|nomor|no\.?|number)\s*[:#-]\s*(.+)$", re.I)),
    (MetadataField.DOCUMENT_DATE, re.compile(r"^(?:tanggal dokumen|document date|tanggal|date)\s*[:#-]\s*(.+)$", re.I)),
    (MetadataField.TITLE, re.compile(r"^(?:judul dokumen|document title|judul|title)\s*[:#-]\s*(.+)$", re.I)),
    (MetadataField.CATEGORY, re.compile(r"^(?:kategori|category)\s*[:#-]\s*(.+)$", re.I)),
    (MetadataField.INSTITUTION, re.compile(r"^(?:institusi|institution|lembaga)\s*[:#-]\s*(.+)$", re.I)),
    (MetadataField.AUTHOR, re.compile(r"^(?:penulis|author)\s*[:#-]\s*(.+)$", re.I)),
)


def candidates_from_text(
    text: str,
    *,
    source: MetadataSource,
    page_number: int,
    line_confidences: tuple[tuple[str, float], ...] = (),
) -> tuple[MetadataCandidate, ...]:
    """Recognize explicitly labelled lines; never infer or normalize values.

    ``confidence`` is an evidence score, not a calibrated probability. OCR
    values use Tesseract's word confidence where available.
    """
    candidates: list[MetadataCandidate] = []
    confidence_by_line = {line: confidence for line, confidence in line_confidences}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        for field, pattern in _LABELS:
            match = pattern.match(line)
            if match:
                value = match.group(1).strip()
                if value and len(value) <= MAX_CANDIDATE_LENGTHS[field]:
                    score = confidence_by_line.get(line, 0.65 if source is MetadataSource.EMBEDDED_TEXT else 0.5)
                    candidates.append(MetadataCandidate(field, value, source, page_number, min(1.0, max(0.0, score))))
                break
    return tuple(candidates)


def candidates_from_pdf_metadata(metadata: dict[str, object] | None) -> tuple[MetadataCandidate, ...]:
    """Return title/author candidates only; PDF metadata is unverified input."""
    if not metadata:
        return ()
    candidates: list[MetadataCandidate] = []
    for key, field in (("title", MetadataField.TITLE), ("author", MetadataField.AUTHOR)):
        value = metadata.get(key)
        if (
            isinstance(value, str)
            and value.strip()
            and len(value.strip()) <= MAX_CANDIDATE_LENGTHS[field]
        ):
            candidates.append(
                MetadataCandidate(
                    field,
                    value.strip(),
                    MetadataSource.PDF_METADATA,
                    None,
                    0.5,
                )
            )
    return tuple(candidates)
