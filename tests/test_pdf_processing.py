"""Synthetic tests for temporary extraction and metadata-only results."""

from __future__ import annotations

import hashlib
from contextlib import contextmanager
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import pytest

from smart_pdf_archive import pdf_processing
from smart_pdf_archive.metadata import MetadataField, MetadataSource
from smart_pdf_archive.ocr import OCRError, OCRErrorCode
from smart_pdf_archive.pdf_intake import PDFIntakeError, PDFIntakeErrorCode


@pytest.mark.parametrize(
    "invalid_timeout",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
        0,
        -1,
        True,
        False,
        "12.5",
        "not-a-number",
    ],
)
def test_invalid_document_timeout_fails_before_pdf_or_ocr_work(
    invalid_timeout: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def unexpected(name: str):
        def fail(*_args: object, **_kwargs: object) -> object:
            calls.append(name)
            raise AssertionError(f"{name} must not run for an invalid timeout")
        return fail

    monkeypatch.setattr(pdf_processing, "open_validated_pdf", unexpected("open"))
    monkeypatch.setattr(pdf_processing, "ensure_ocr_available", unexpected("setup"))
    monkeypatch.setattr(pdf_processing, "recognize_page", unexpected("ocr/render"))
    with pytest.raises(ValueError, match="document_timeout_seconds must be a finite positive number"):
        pdf_processing.process_pdf_for_metadata("synthetic", document_timeout_seconds=invalid_timeout)
    assert calls == []


@pytest.mark.parametrize("timeout", [1, 1.25, Decimal("1.5"), Fraction(3, 2)])
def test_valid_finite_numeric_document_timeout_is_accepted(
    monkeypatch: pytest.MonkeyPatch, timeout: object
) -> None:
    clock = FakeClock()
    _mock_validated_document(monkeypatch, FakeDocument(("A" * 50,)))
    result = pdf_processing.process_pdf_for_metadata(
        "synthetic", document_timeout_seconds=timeout, clock=clock
    )
    assert result.status is pdf_processing.ProcessingStatus.COMPLETE
    assert result.pages[0].status is pdf_processing.PageProcessingStatus.EMBEDDED_TEXT


@pytest.fixture
def fitz():
    return pytest.importorskip("fitz")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_pdf(fitz, path: Path, lines: tuple[str, ...]) -> None:
    document = fitz.open()
    try:
        page = document.new_page()
        for index, line in enumerate(lines):
            page.insert_text((60, 80 + index * 24), line, fontsize=12)
        document.save(path)
    finally:
        document.close()


def test_text_quality_boundaries() -> None:
    usable = "A" * 40
    assert pdf_processing.assess_text_quality(usable).usable
    assert not pdf_processing.assess_text_quality("A" * 39).usable
    assert not pdf_processing.assess_text_quality("A" * 40 + " " * 41).usable
    assert not pdf_processing.assess_text_quality("\ufffd" + "A" * 40).usable
    assert pdf_processing.assess_text_quality("A" * 40 + "\n" * 20).usable


def test_alphanumeric_ratio_exact_boundary_and_just_below() -> None:
    exact = pdf_processing.assess_text_quality("A" * 40 + " " * 40)
    below = pdf_processing.assess_text_quality("A" * 40 + " " * 41)
    assert exact.alphanumeric_ratio == 0.5
    assert exact.usable
    assert below.alphanumeric_ratio < 0.5
    assert not below.usable


def test_printable_ratio_exact_boundary_and_just_below() -> None:
    exact = pdf_processing.assess_text_quality("A" * 98 + "\u200b" * 2)
    below = pdf_processing.assess_text_quality("A" * 97 + "\u200b" * 3)
    assert exact.printable_ratio == 0.98
    assert exact.usable
    assert below.printable_ratio == 0.97
    assert not below.usable


def test_replacement_control_ratio_exact_boundary_and_just_above() -> None:
    exact = pdf_processing.assess_text_quality("A" * 99 + "\ufffd")
    above = pdf_processing.assess_text_quality("A" * 98 + "\ufffd" * 2)
    assert exact.replacement_control_ratio == 0.01
    assert exact.usable
    assert above.replacement_control_ratio == 0.02
    assert not above.usable


def test_layout_controls_are_excluded_from_printable_and_control_denominators() -> None:
    text = "A" * 99 + "\x01" + "\n" * 100
    quality = pdf_processing.assess_text_quality(text)
    assert quality.printable_ratio == 0.99
    assert quality.replacement_control_ratio == 0.01
    assert quality.alphanumeric_ratio == 99 / 200


def test_empty_text_fails_quality_assessment() -> None:
    quality = pdf_processing.assess_text_quality("")
    assert not quality.usable
    assert quality.alphanumeric_ratio == 0
    assert quality.printable_ratio == 0
    assert quality.replacement_control_ratio == 0


def test_embedded_text_yields_candidates_but_not_text_and_preserves_source(
    fitz, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "synthetic.pdf"
    _write_pdf(fitz, source, ("NOMOR DOKUMEN: 000731", "A" * 60))
    before = _digest(source)

    def unexpected_ocr(*args: object, **kwargs: object) -> object:
        raise AssertionError("Usable embedded text must not invoke OCR")

    monkeypatch.setattr(pdf_processing, "ensure_ocr_available", unexpected_ocr)
    result = pdf_processing.process_pdf_for_metadata(source)

    candidate = next(c for c in result.candidates if c.field is MetadataField.DOCUMENT_NUMBER)
    assert candidate.value == "000731"
    assert candidate.source is MetadataSource.EMBEDDED_TEXT
    assert candidate.page_number == 1
    assert not hasattr(result, "text")
    assert "NOMOR DOKUMEN" not in repr(result)
    assert _digest(source) == before


def test_unusable_embedded_text_uses_ocr_and_returns_only_candidate(
    fitz, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "synthetic.pdf"
    _write_pdf(fitz, source, ())
    before = _digest(source)
    monkeypatch.setattr(pdf_processing, "ensure_ocr_available", lambda: None)
    monkeypatch.setattr(
        pdf_processing,
        "recognize_page",
        lambda page, timeout_seconds, **kwargs: type(
            "OCR",
            (),
            {
                "text": "NOMOR DOKUMEN: 000731",
                "line_confidences": (
                    ("NOMOR DOKUMEN: 000731", 0.91),
                ),
            },
        )(),
    )

    result = pdf_processing.process_pdf_for_metadata(source)

    candidate = next(c for c in result.candidates if c.field is MetadataField.DOCUMENT_NUMBER)
    assert candidate.value == "000731"
    assert candidate.source is MetadataSource.OCR
    assert candidate.confidence == 0.91
    assert "NOMOR DOKUMEN" not in repr(result)


def test_ocr_error_is_structured_partial_and_source_unchanged(
    fitz, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "synthetic.pdf"
    _write_pdf(fitz, source, ())
    before = _digest(source)
    monkeypatch.setattr(pdf_processing, "ensure_ocr_available", lambda: None)

    def timeout(*args: object, **kwargs: object) -> object:
        raise OCRError(OCRErrorCode.PAGE_TIMEOUT)

    monkeypatch.setattr(pdf_processing, "recognize_page", timeout)
    result = pdf_processing.process_pdf_for_metadata(source)
    assert result.status.value == "partial"
    assert result.pages[0].error_code == OCRErrorCode.PAGE_TIMEOUT
    assert _digest(source) == before


def test_oversized_or_invalid_input_remains_intake_error(tmp_path: Path) -> None:
    source = tmp_path / "not.pdf"
    source.write_text("not a PDF", encoding="utf-8")
    with pytest.raises(PDFIntakeError) as caught:
        pdf_processing.process_pdf_for_metadata(source)
    assert caught.value.code is PDFIntakeErrorCode.INVALID_SIGNATURE


def test_document_deadline_stops_remaining_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()
    _mock_validated_document(monkeypatch, FakeDocument(("A" * 50, "B" * 50)))
    monkeypatch.setattr(
        pdf_processing,
        "candidates_from_pdf_metadata",
        lambda _metadata: setattr(clock, "now", 1.0) or (),
    )
    result = pdf_processing.process_pdf_for_metadata(
        "synthetic", document_timeout_seconds=1, clock=clock
    )
    assert result.status is pdf_processing.ProcessingStatus.OCR_BUDGET_EXCEEDED
    assert [page.status for page in result.pages] == [
        pdf_processing.PageProcessingStatus.OCR_BUDGET_EXCEEDED,
        pdf_processing.PageProcessingStatus.OCR_BUDGET_EXCEEDED,
    ]


def test_document_budget_is_capped_at_900_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()
    _mock_validated_document(monkeypatch, FakeDocument(("A" * 50,)))
    monkeypatch.setattr(
        pdf_processing,
        "candidates_from_pdf_metadata",
        lambda _metadata: setattr(clock, "now", 900.0) or (),
    )
    result = pdf_processing.process_pdf_for_metadata(
        "synthetic", document_timeout_seconds=1200, clock=clock
    )
    assert result.status is pdf_processing.ProcessingStatus.OCR_BUDGET_EXCEEDED


def test_ocr_page_timeout_is_capped_at_thirty_seconds(fitz, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # The processor caps the argument even when a larger document budget is provided.
    source = tmp_path / "synthetic.pdf"
    _write_pdf(fitz, source, ())
    monkeypatch.setattr(pdf_processing, "ensure_ocr_available", lambda: None)
    observed: list[float] = []

    def fake_ocr(
        page: object,
        *,
        timeout_seconds: float,
        **kwargs: object,
    ) -> object:
        observed.append(timeout_seconds)
        raise OCRError(OCRErrorCode.PAGE_TIMEOUT)

    monkeypatch.setattr(pdf_processing, "recognize_page", fake_ocr)
    pdf_processing.process_pdf_for_metadata(source, document_timeout_seconds=900)
    assert len(observed) == 1
    assert 0 < observed[0] <= 30
    assert observed[0] == pytest.approx(30, abs=1e-3)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakePage:
    def __init__(self, text: str) -> None:
        self.text = text

    def get_text(self, *_args: object, **_kwargs: object) -> str:
        return self.text


class FakeDocument:
    def __init__(self, texts: tuple[str, ...]) -> None:
        self.pages = [FakePage(text) for text in texts]
        self.page_count = len(self.pages)
        self.metadata = {}

    def load_page(self, index: int) -> FakePage:
        return self.pages[index]


def _mock_validated_document(
    monkeypatch: pytest.MonkeyPatch, document: FakeDocument
) -> None:
    @contextmanager
    def validated(*_args: object, **_kwargs: object):
        yield SimpleNamespace(document=document, file_size_bytes=20, page_count=document.page_count)

    monkeypatch.setattr(pdf_processing, "open_validated_pdf", validated)


@pytest.mark.parametrize(
    ("elapsed", "expected_status"),
    [
        (9.0, pdf_processing.ProcessingStatus.COMPLETE),
        (10.0, pdf_processing.ProcessingStatus.OCR_BUDGET_EXCEEDED),
        (11.0, pdf_processing.ProcessingStatus.OCR_BUDGET_EXCEEDED),
    ],
)
def test_document_deadline_before_at_and_after(
    monkeypatch: pytest.MonkeyPatch, elapsed: float, expected_status
) -> None:
    clock = FakeClock()
    document = FakeDocument(("A" * 50,))
    _mock_validated_document(monkeypatch, document)
    document.metadata = None
    monkeypatch.setattr(
        pdf_processing,
        "candidates_from_pdf_metadata",
        lambda _metadata: setattr(clock, "now", elapsed) or (),
    )

    result = pdf_processing.process_pdf_for_metadata(
        "synthetic", document_timeout_seconds=10, clock=clock
    )

    assert result.status is expected_status
    if elapsed >= 10:
        assert result.pages[0].status is pdf_processing.PageProcessingStatus.OCR_BUDGET_EXCEEDED


def test_ocr_setup_time_is_subtracted_from_shared_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()
    _mock_validated_document(monkeypatch, FakeDocument(("",)))
    monkeypatch.setattr(pdf_processing, "ensure_ocr_available", lambda: clock.advance(10))
    observed: list[float] = []

    def fake_ocr(*_args: object, timeout_seconds: float, **_kwargs: object) -> object:
        observed.append(timeout_seconds)
        return SimpleNamespace(text="", line_confidences=())

    monkeypatch.setattr(pdf_processing, "recognize_page", fake_ocr)
    result = pdf_processing.process_pdf_for_metadata(
        "synthetic", document_timeout_seconds=100, clock=clock
    )

    assert observed == [20]
    assert result.status is pdf_processing.ProcessingStatus.COMPLETE


def test_multiple_pages_share_one_document_deadline_and_cap_page_ocr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FakeClock()
    _mock_validated_document(monkeypatch, FakeDocument(("", "")))
    monkeypatch.setattr(pdf_processing, "ensure_ocr_available", lambda: None)
    observed: list[float] = []

    def fake_ocr(*_args: object, timeout_seconds: float, **_kwargs: object) -> object:
        observed.append(timeout_seconds)
        clock.advance(20 if len(observed) == 1 else 25)
        return SimpleNamespace(text="", line_confidences=())

    monkeypatch.setattr(pdf_processing, "recognize_page", fake_ocr)
    result = pdf_processing.process_pdf_for_metadata(
        "synthetic", document_timeout_seconds=45, clock=clock
    )

    assert observed == [30, 25]
    assert result.status is pdf_processing.ProcessingStatus.OCR_BUDGET_EXCEEDED
    assert result.pages[1].status is pdf_processing.PageProcessingStatus.OCR_BUDGET_EXCEEDED


def test_successful_metadata_processing_reports_close_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from smart_pdf_archive import pdf_intake

    source = tmp_path / "synthetic.pdf"
    source.write_bytes(b"%PDF-1.7\nsynthetic")

    class Document:
        is_encrypted = False
        needs_pass = False
        page_count = 1
        metadata = {}

        def load_page(self, _index: int) -> FakePage:
            return FakePage("A" * 50)

        def close(self) -> None:
            raise RuntimeError("private close failure")

    monkeypatch.setattr(pdf_intake, "_open_document", lambda _: Document())
    with pytest.raises(PDFIntakeError) as caught:
        pdf_processing.process_pdf_for_metadata(source)
    assert caught.value.code is PDFIntakeErrorCode.DOCUMENT_CLOSE_FAILED
    assert "private close failure" not in str(caught.value)
    assert str(source) not in str(caught.value)
