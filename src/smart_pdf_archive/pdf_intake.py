"""Read-only PDF format validation and bounded structural inspection.

The configured ``max_pdf_size_mb`` uses a binary MiB boundary:
``max_pdf_size_mb * 1,048,576`` bytes. A file exactly at that byte limit is
accepted; a file with even one additional byte is rejected.

Successful inspection confirms only that a PDF can be opened for the requested
structural checks. It does not establish that the document is safe.
"""

from __future__ import annotations

import os
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Iterator

from smart_pdf_archive.config import DEFAULT_SETTINGS, Settings

_PDF_HEADER_SEARCH_BYTES = 1024
_BYTES_PER_MIB = 1024 * 1024


class PDFIntakeErrorCode(str, Enum):
    """Non-sensitive reasons why a source could not be inspected."""

    INVALID_PATH = "invalid_path"
    NOT_FOUND = "not_found"
    NOT_REGULAR_FILE = "not_regular_file"
    INACCESSIBLE = "inaccessible"
    EMPTY_FILE = "empty_file"
    FILE_TOO_LARGE = "file_too_large"
    SOURCE_CHANGED = "source_changed_during_read"
    INVALID_SIGNATURE = "invalid_pdf_signature"
    PDF_OPEN_FAILED = "pdf_open_failed"
    PDF_INSPECTION_FAILED = "pdf_inspection_failed"
    ENCRYPTED = "encrypted_pdf"
    EMPTY_PDF = "empty_pdf"
    TOO_MANY_PAGES = "page_limit_exceeded"
    PYMUPDF_UNAVAILABLE = "pymupdf_unavailable"
    DOCUMENT_CLOSE_FAILED = "document_close_failed"
    PROCESSING_FAILED = "processing_failed"


_ERROR_MESSAGES = {
    PDFIntakeErrorCode.INVALID_PATH: "The source path is invalid.",
    PDFIntakeErrorCode.NOT_FOUND: "The source file was not found.",
    PDFIntakeErrorCode.NOT_REGULAR_FILE: "The source must be a regular file.",
    PDFIntakeErrorCode.INACCESSIBLE: "The source file cannot be read.",
    PDFIntakeErrorCode.EMPTY_FILE: "The source file is empty.",
    PDFIntakeErrorCode.FILE_TOO_LARGE: "The source exceeds the configured size limit.",
    PDFIntakeErrorCode.SOURCE_CHANGED: "The source changed during inspection.",
    PDFIntakeErrorCode.INVALID_SIGNATURE: "The source does not have a PDF signature.",
    PDFIntakeErrorCode.PDF_OPEN_FAILED: "The source could not be opened as a PDF.",
    PDFIntakeErrorCode.PDF_INSPECTION_FAILED: "The PDF could not be inspected.",
    PDFIntakeErrorCode.ENCRYPTED: "Encrypted or password-protected PDFs are not supported.",
    PDFIntakeErrorCode.EMPTY_PDF: "The PDF contains no pages.",
    PDFIntakeErrorCode.TOO_MANY_PAGES: "The PDF exceeds the configured page limit.",
    PDFIntakeErrorCode.PYMUPDF_UNAVAILABLE: "PyMuPDF is unavailable for local inspection.",
    PDFIntakeErrorCode.DOCUMENT_CLOSE_FAILED: "The PDF inspection handle could not be closed.",
    PDFIntakeErrorCode.PROCESSING_FAILED: "PDF metadata processing failed.",
}


class PDFIntakeError(Exception):
    """Safe, structured intake failure without source paths or PDF contents."""

    def __init__(self, code: PDFIntakeErrorCode) -> None:
        self.code = code
        super().__init__(_ERROR_MESSAGES[code])


@dataclass(frozen=True)
class PDFInspection:
    """Non-sensitive structural facts about an inspected PDF."""

    file_size_bytes: int
    page_count: int


@dataclass(frozen=True)
class ValidatedPDFDocument:
    """An open PyMuPDF document backed by the exact bytes intake validated."""

    document: object
    file_size_bytes: int
    page_count: int


def _open_document(pdf_bytes: bytes) -> object:
    try:
        import fitz
    except ImportError:
        raise PDFIntakeError(PDFIntakeErrorCode.PYMUPDF_UNAVAILABLE) from None
    return fitz.open(stream=pdf_bytes, filetype="pdf")


def _read_source(source_path: Path, byte_limit: int) -> bytes:
    try:
        if not source_path.exists():
            raise PDFIntakeError(PDFIntakeErrorCode.NOT_FOUND)
        if not source_path.is_file():
            raise PDFIntakeError(PDFIntakeErrorCode.NOT_REGULAR_FILE)

        with source_path.open("rb") as source:
            source_stat = os.fstat(source.fileno())
            if not stat.S_ISREG(source_stat.st_mode):
                raise PDFIntakeError(PDFIntakeErrorCode.NOT_REGULAR_FILE)
            if source_stat.st_size == 0:
                raise PDFIntakeError(PDFIntakeErrorCode.EMPTY_FILE)
            if source_stat.st_size > byte_limit:
                raise PDFIntakeError(PDFIntakeErrorCode.FILE_TOO_LARGE)

            pdf_bytes = source.read(byte_limit + 1)
            if len(pdf_bytes) > byte_limit:
                raise PDFIntakeError(PDFIntakeErrorCode.FILE_TOO_LARGE)
            if len(pdf_bytes) != source_stat.st_size:
                raise PDFIntakeError(PDFIntakeErrorCode.SOURCE_CHANGED)
            if not pdf_bytes:
                raise PDFIntakeError(PDFIntakeErrorCode.EMPTY_FILE)
            return pdf_bytes
    except PDFIntakeError:
        raise
    except FileNotFoundError:
        raise PDFIntakeError(PDFIntakeErrorCode.NOT_FOUND) from None
    except IsADirectoryError:
        raise PDFIntakeError(PDFIntakeErrorCode.NOT_REGULAR_FILE) from None
    except (OSError, ValueError):
        raise PDFIntakeError(PDFIntakeErrorCode.INACCESSIBLE) from None


@contextmanager
def open_validated_pdf(
    source_path: str | os.PathLike[str],
    settings: Settings = DEFAULT_SETTINGS,
) -> Iterator[ValidatedPDFDocument]:
    """Open one validated, read-only byte snapshot for downstream processing.

    The source is opened read-only and read into bounded memory. The PDF header
    must occur within the first 1,024 bytes, and PyMuPDF must successfully open
    those same bytes as a PDF. No filename extension is trusted. The open
    document is closed on every path after PyMuPDF opens it. Neither the source
    path nor document contents are placed in the yielded session.
    """
    try:
        path = Path(source_path)
    except (TypeError, ValueError, OSError):
        raise PDFIntakeError(PDFIntakeErrorCode.INVALID_PATH) from None

    byte_limit = settings.max_pdf_size_mb * _BYTES_PER_MIB
    pdf_bytes = _read_source(path, byte_limit)
    if b"%PDF-" not in pdf_bytes[:_PDF_HEADER_SEARCH_BYTES]:
        raise PDFIntakeError(PDFIntakeErrorCode.INVALID_SIGNATURE)

    try:
        document = _open_document(pdf_bytes)
    except PDFIntakeError:
        raise
    except Exception:
        raise PDFIntakeError(PDFIntakeErrorCode.PDF_OPEN_FAILED) from None

    primary_error: BaseException | None = None
    try:
        try:
            if bool(document.is_encrypted) or bool(document.needs_pass):
                raise PDFIntakeError(PDFIntakeErrorCode.ENCRYPTED)
            page_count = int(document.page_count)
            if page_count <= 0:
                raise PDFIntakeError(PDFIntakeErrorCode.EMPTY_PDF)
            if page_count > settings.max_pdf_pages:
                raise PDFIntakeError(PDFIntakeErrorCode.TOO_MANY_PAGES)
            session = ValidatedPDFDocument(
                document=document,
                file_size_bytes=len(pdf_bytes),
                page_count=page_count,
            )
        except PDFIntakeError as error:
            primary_error = error
            raise
        except Exception:
            primary_error = PDFIntakeError(PDFIntakeErrorCode.PDF_INSPECTION_FAILED)
            raise primary_error from None
        except BaseException as error:
            primary_error = error
            raise
        try:
            yield session
        except BaseException as error:
            primary_error = error
            raise
    finally:
        try:
            document.close()
        except Exception:
            if primary_error is None:
                raise PDFIntakeError(
                    PDFIntakeErrorCode.DOCUMENT_CLOSE_FAILED
                ) from None
            else:
                primary_error.add_note("PDF document closure also failed.")
        except BaseException:
            if primary_error is None:
                raise PDFIntakeError(
                    PDFIntakeErrorCode.DOCUMENT_CLOSE_FAILED
                ) from None
            primary_error.add_note("PDF document closure also failed.")


def inspect_pdf(
    source_path: str | os.PathLike[str],
    settings: Settings = DEFAULT_SETTINGS,
) -> PDFInspection:
    """Validate and inspect a PDF without modifying or extracting its text.

    This convenience function uses the same validated byte snapshot and
    document lifecycle as Phase 4 processing, then returns non-sensitive
    structural facts only.
    """
    with open_validated_pdf(source_path, settings) as validated:
        return PDFInspection(
            file_size_bytes=validated.file_size_bytes,
            page_count=validated.page_count,
        )
