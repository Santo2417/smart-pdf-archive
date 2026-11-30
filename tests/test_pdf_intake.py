"""Synthetic tests for bounded, read-only PDF intake."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from smart_pdf_archive import pdf_intake
from smart_pdf_archive.config import Settings
from smart_pdf_archive.pdf_intake import (
    PDFInspection,
    PDFIntakeError,
    PDFIntakeErrorCode,
    inspect_pdf,
    open_validated_pdf,
)


@pytest.fixture
def fitz():
    return pytest.importorskip("fitz")


def _make_pdf(fitz, path: Path, page_count: int = 1) -> None:
    document = fitz.open()
    try:
        for _ in range(page_count):
            page = document.new_page()
            page.insert_text((72, 72), "Synthetic intake fixture")
        document.save(str(path))
    finally:
        document.close()


def _make_zero_page_pdf() -> bytes:
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [] /Count 0 >>",
    )
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for object_number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{object_number} 0 obj\n".encode("ascii"))
        pdf.extend(body + b"\nendobj\n")

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    )
    pdf.extend(trailer.encode("ascii"))
    return bytes(pdf)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_valid_text_pdf_is_inspected_without_returning_text(
    fitz, tmp_path: Path
) -> None:
    source = tmp_path / "synthetic.pdf"
    _make_pdf(fitz, source)
    before = _digest(source)

    result = inspect_pdf(source)

    assert isinstance(result, PDFInspection)
    assert result.page_count == 1
    assert result.file_size_bytes == source.stat().st_size
    assert not hasattr(result, "text")
    assert _digest(source) == before


@pytest.mark.parametrize("name", ["synthetic.bin", "synthetic_no_extension"])
def test_valid_pdf_does_not_require_a_pdf_extension(
    fitz, tmp_path: Path, name: str
) -> None:
    source = tmp_path / name
    _make_pdf(fitz, source)
    before = _digest(source)

    result = inspect_pdf(source)

    assert result.page_count == 1
    assert _digest(source) == before


def test_non_pdf_with_pdf_extension_is_rejected_without_changes(
    tmp_path: Path,
) -> None:
    source = tmp_path / "not_a_pdf.pdf"
    source.write_bytes(b"This synthetic fixture is not a PDF.")
    before = _digest(source)

    with pytest.raises(PDFIntakeError) as error:
        inspect_pdf(source)

    assert error.value.code is PDFIntakeErrorCode.INVALID_SIGNATURE
    assert "not_a_pdf.pdf" not in str(error.value)
    assert _digest(source) == before


def test_empty_file_is_rejected(tmp_path: Path) -> None:
    source = tmp_path / "empty.pdf"
    source.write_bytes(b"")
    before = _digest(source)

    with pytest.raises(PDFIntakeError) as error:
        inspect_pdf(source)

    assert error.value.code is PDFIntakeErrorCode.EMPTY_FILE
    assert _digest(source) == before


@pytest.mark.parametrize(
    "payload",
    [b"%PDF-1.7\n", b"%PDF-1.7\ntruncated synthetic fixture"],
)
def test_malformed_or_truncated_pdf_is_rejected(
    fitz, tmp_path: Path, payload: bytes
) -> None:
    source = tmp_path / "malformed.pdf"
    source.write_bytes(payload)
    before = _digest(source)

    with pytest.raises(PDFIntakeError):
        inspect_pdf(source)

    assert _digest(source) == before


def test_empty_pdf_document_is_rejected(fitz, tmp_path: Path) -> None:
    source = tmp_path / "zero_pages.pdf"
    pdf_bytes = _make_zero_page_pdf()
    with fitz.open(stream=pdf_bytes, filetype="pdf") as document:
        assert document.page_count == 0
    source.write_bytes(pdf_bytes)
    before = _digest(source)

    with pytest.raises(PDFIntakeError) as error:
        inspect_pdf(source)

    assert error.value.code is PDFIntakeErrorCode.EMPTY_PDF
    assert _digest(source) == before


def test_encrypted_pdf_is_rejected_and_unchanged(fitz, tmp_path: Path) -> None:
    source = tmp_path / "encrypted.pdf"
    document = fitz.open()
    try:
        document.new_page().insert_text((72, 72), "Synthetic encrypted fixture")
        document.save(
            str(source),
            encryption=fitz.PDF_ENCRYPT_AES_256,
            owner_pw="synthetic-owner",
            user_pw="synthetic-user",
        )
    finally:
        document.close()
    before = _digest(source)

    with pytest.raises(PDFIntakeError) as error:
        inspect_pdf(source)

    assert error.value.code is PDFIntakeErrorCode.ENCRYPTED
    assert _digest(source) == before


def test_file_larger_than_limit_is_rejected_before_pdf_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "oversized.pdf"
    limit_bytes = 1 * 1024 * 1024
    source.write_bytes(b"%PDF-" + b"0" * limit_bytes)
    before = _digest(source)

    def unexpected_open(_: bytes) -> object:
        raise AssertionError("Oversized input must be rejected before PyMuPDF.")

    monkeypatch.setattr(pdf_intake, "_open_document", unexpected_open)
    with pytest.raises(PDFIntakeError) as error:
        inspect_pdf(source, Settings(max_pdf_size_mb=1))

    assert error.value.code is PDFIntakeErrorCode.FILE_TOO_LARGE
    assert _digest(source) == before


def test_exact_size_limit_is_accepted_and_one_byte_over_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class OnePageDocument:
        is_encrypted = False
        needs_pass = False
        page_count = 1

        def close(self) -> None:
            pass

    limit_bytes = 1024 * 1024
    exact_limit = tmp_path / "exact_limit.pdf"
    exact_limit.write_bytes(b"%PDF-1.7\n" + b" " * (limit_bytes - 9))
    monkeypatch.setattr(pdf_intake, "_open_document", lambda _: OnePageDocument())

    result = inspect_pdf(exact_limit, Settings(max_pdf_size_mb=1))

    assert result.file_size_bytes == limit_bytes
    over_limit = tmp_path / "over_limit.pdf"
    over_limit.write_bytes(exact_limit.read_bytes() + b" ")
    with pytest.raises(PDFIntakeError) as error:
        inspect_pdf(over_limit, Settings(max_pdf_size_mb=1))
    assert error.value.code is PDFIntakeErrorCode.FILE_TOO_LARGE


def test_page_count_limit_is_enforced_and_document_is_closed(
    fitz, tmp_path: Path
) -> None:
    source = tmp_path / "too_many_pages.pdf"
    _make_pdf(fitz, source, page_count=2)
    before = _digest(source)

    with pytest.raises(PDFIntakeError) as error:
        inspect_pdf(source, Settings(max_pdf_pages=1))

    assert error.value.code is PDFIntakeErrorCode.TOO_MANY_PAGES
    assert _digest(source) == before


def test_exact_page_limit_is_accepted_and_one_over_is_rejected_unchanged(
    fitz, tmp_path: Path
) -> None:
    page_limit = 3
    exact_limit = tmp_path / "exact_page_limit.pdf"
    one_over = tmp_path / "one_page_over.pdf"
    _make_pdf(fitz, exact_limit, page_count=page_limit)
    _make_pdf(fitz, one_over, page_count=page_limit + 1)
    exact_before = _digest(exact_limit)
    over_before = _digest(one_over)
    settings = Settings(max_pdf_pages=page_limit)

    result = inspect_pdf(exact_limit, settings)

    assert result.page_count == page_limit
    assert _digest(exact_limit) == exact_before
    with pytest.raises(PDFIntakeError) as error:
        inspect_pdf(one_over, settings)
    assert error.value.code is PDFIntakeErrorCode.TOO_MANY_PAGES
    assert _digest(one_over) == over_before


def test_document_handle_is_closed_after_successful_inspection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class OnePageDocument:
        is_encrypted = False
        needs_pass = False
        page_count = 1
        closed = False

        def close(self) -> None:
            self.closed = True

    source = tmp_path / "synthetic.pdf"
    source.write_bytes(b"%PDF-1.7\nsynthetic bytes")
    document = OnePageDocument()
    monkeypatch.setattr(pdf_intake, "_open_document", lambda _: document)

    result = inspect_pdf(source)

    assert result.page_count == 1
    assert document.closed


def test_close_failure_after_success_returns_close_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class CloseFailingDocument:
        is_encrypted = False
        needs_pass = False
        page_count = 1

        def close(self) -> None:
            raise RuntimeError("synthetic private close detail")

    source = tmp_path / "synthetic.pdf"
    source.write_bytes(b"%PDF-1.7\nsynthetic bytes")
    monkeypatch.setattr(
        pdf_intake, "_open_document", lambda _: CloseFailingDocument()
    )

    with pytest.raises(PDFIntakeError) as error:
        inspect_pdf(source)

    assert error.value.code is PDFIntakeErrorCode.DOCUMENT_CLOSE_FAILED
    assert "synthetic private close detail" not in str(error.value)
    assert str(source) not in str(error.value)


def test_close_failure_does_not_replace_inspection_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class EncryptedCloseFailingDocument:
        is_encrypted = True
        needs_pass = True
        page_count = 1

        def close(self) -> None:
            raise RuntimeError("synthetic private close detail")

    source = tmp_path / "synthetic.pdf"
    source.write_bytes(b"%PDF-1.7\nsynthetic bytes")
    monkeypatch.setattr(
        pdf_intake,
        "_open_document",
        lambda _: EncryptedCloseFailingDocument(),
    )

    with pytest.raises(PDFIntakeError) as error:
        inspect_pdf(source)

    assert error.value.code is PDFIntakeErrorCode.ENCRYPTED
    assert error.value.__notes__ == ["PDF document closure also failed."]
    assert "synthetic private close detail" not in str(error.value)
    assert str(source) not in str(error.value)


def test_document_handle_is_closed_on_validation_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class EncryptedDocument:
        is_encrypted = True
        needs_pass = True
        page_count = 1
        closed = False

        def close(self) -> None:
            self.closed = True

    source = tmp_path / "synthetic.pdf"
    source.write_bytes(b"%PDF-1.7\nsynthetic bytes")
    document = EncryptedDocument()
    monkeypatch.setattr(pdf_intake, "_open_document", lambda _: document)

    with pytest.raises(PDFIntakeError) as error:
        inspect_pdf(source)

    assert error.value.code is PDFIntakeErrorCode.ENCRYPTED
    assert document.closed


def test_missing_and_non_regular_sources_fail_structurally(tmp_path: Path) -> None:
    with pytest.raises(PDFIntakeError) as missing_error:
        inspect_pdf(tmp_path / "missing.pdf")
    assert missing_error.value.code is PDFIntakeErrorCode.NOT_FOUND

    with pytest.raises(PDFIntakeError) as directory_error:
        inspect_pdf(tmp_path)
    assert directory_error.value.code is PDFIntakeErrorCode.NOT_REGULAR_FILE


def _fake_intake_document(*, close_error: BaseException | None = None):
    class Document:
        is_encrypted = False
        needs_pass = False
        page_count = 1

        def close(self) -> None:
            if close_error is not None:
                raise close_error

    return Document()


def test_open_validated_pdf_preserves_body_error_and_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "synthetic.pdf"
    source.write_bytes(b"%PDF-1.7\nsynthetic")
    document = _fake_intake_document()
    closed: list[bool] = []
    original_close = document.close
    document.close = lambda: (closed.append(True), original_close())[1]
    monkeypatch.setattr(pdf_intake, "_open_document", lambda _: document)
    failure = RuntimeError("synthetic body failure")

    with pytest.raises(RuntimeError) as caught:
        with open_validated_pdf(source):
            raise failure

    assert caught.value is failure
    assert closed == [True]


def test_open_validated_pdf_preserves_body_error_when_close_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "synthetic.pdf"
    source.write_bytes(b"%PDF-1.7\nsynthetic")
    close_failure = RuntimeError("private close detail")
    monkeypatch.setattr(
        pdf_intake,
        "_open_document",
        lambda _: _fake_intake_document(close_error=close_failure),
    )
    failure = RuntimeError("primary body failure")

    with pytest.raises(RuntimeError) as caught:
        with open_validated_pdf(source):
            raise failure

    assert caught.value is failure
    assert caught.value.__notes__ == ["PDF document closure also failed."]
    assert "private close detail" not in str(caught.value)
    assert str(source) not in str(caught.value)


@pytest.mark.parametrize("error_type", [KeyboardInterrupt, SystemExit])
def test_open_validated_pdf_preserves_baseexception_during_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[BaseException],
) -> None:
    source = tmp_path / "synthetic.pdf"
    source.write_bytes(b"%PDF-1.7\nsynthetic")
    primary_failure = error_type("primary validation interrupt")
    close_failure = RuntimeError("private close detail")

    class InterruptingDocument:
        is_encrypted = False
        needs_pass = False

        @property
        def page_count(self) -> int:
            raise primary_failure

        def close(self) -> None:
            raise close_failure

    monkeypatch.setattr(pdf_intake, "_open_document", lambda _: InterruptingDocument())
    with pytest.raises(error_type) as caught:
        with open_validated_pdf(source):
            pytest.fail("Validation interruption must prevent yielding")

    assert caught.value is primary_failure
    assert caught.value.__notes__ == ["PDF document closure also failed."]
    assert "private close detail" not in str(caught.value)


def test_open_validated_pdf_keeps_validation_error_when_close_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "synthetic.pdf"
    source.write_bytes(b"%PDF-1.7\nsynthetic")
    close_failure = RuntimeError("private close detail")
    document = _fake_intake_document(close_error=close_failure)
    document.is_encrypted = True
    monkeypatch.setattr(pdf_intake, "_open_document", lambda _: document)
    with pytest.raises(PDFIntakeError) as caught:
        inspect_pdf(source)
    assert caught.value.code is PDFIntakeErrorCode.ENCRYPTED
    assert caught.value.__notes__ == ["PDF document closure also failed."]
