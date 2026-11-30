"""Focused privacy and boundary tests for metadata candidates."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from smart_pdf_archive import pdf_processing
from smart_pdf_archive.metadata import (
    MAX_CANDIDATE_LENGTHS,
    MetadataCandidate,
    MetadataField,
    MetadataSource,
    VerificationStatus,
    candidates_from_pdf_metadata,
    candidates_from_text,
)

_LABELS = {
    MetadataField.DOCUMENT_NUMBER: "Nomor Dokumen",
    MetadataField.DOCUMENT_DATE: "Tanggal Dokumen",
    MetadataField.TITLE: "Judul Dokumen",
    MetadataField.CATEGORY: "Kategori",
    MetadataField.INSTITUTION: "Institusi",
    MetadataField.AUTHOR: "Penulis",
}


@pytest.mark.parametrize("field", list(MetadataField))
def test_direct_candidate_construction_enforces_each_field_limit(
    field: MetadataField,
) -> None:
    limit = MAX_CANDIDATE_LENGTHS[field]
    value = "X" * limit
    candidate = MetadataCandidate(
        field, value, MetadataSource.EMBEDDED_TEXT, None, 0.75
    )
    assert candidate.value == value
    assert candidate.page_number is None
    assert candidate.confidence == 0.75
    assert candidate.verification_status is VerificationStatus.UNVERIFIED

    rejected_value = "X" * (limit + 1)
    with pytest.raises(ValueError, match="exceeds the field length limit") as caught:
        MetadataCandidate(
            field, rejected_value, MetadataSource.OCR, 1, 0.5
        )
    assert rejected_value not in str(caught.value)


def test_direct_candidate_optional_page_and_non_default_verification() -> None:
    candidate = MetadataCandidate(
        MetadataField.TITLE,
        "Approved title",
        MetadataSource.PDF_METADATA,
        None,
        0.8,
        VerificationStatus.UNVERIFIED,
    )
    assert candidate.page_number is None
    assert candidate.value == "Approved title"
    assert candidate.source is MetadataSource.PDF_METADATA
    assert candidate.confidence == 0.8
    assert candidate.verification_status is VerificationStatus.UNVERIFIED


@pytest.mark.parametrize("source", [MetadataSource.EMBEDDED_TEXT, MetadataSource.OCR])
@pytest.mark.parametrize("field", list(MetadataField))
def test_text_candidates_accept_exact_limit_and_reject_one_over(
    source: MetadataSource, field: MetadataField
) -> None:
    limit = MAX_CANDIDATE_LENGTHS[field]
    exact_value = "0" * limit if field is MetadataField.DOCUMENT_NUMBER else "X" * limit
    label = _LABELS[field]
    exact = candidates_from_text(
        f"{label}: {exact_value}", source=source, page_number=2
    )
    over = candidates_from_text(
        f"{label}: {exact_value}X", source=source, page_number=2
    )

    assert len(exact) == 1
    assert exact[0].field is field
    assert exact[0].value == exact_value
    assert exact[0].source is source
    assert exact[0].verification_status is VerificationStatus.UNVERIFIED
    assert over == ()


@pytest.mark.parametrize(
    ("key", "field"),
    [("title", MetadataField.TITLE), ("author", MetadataField.AUTHOR)],
)
def test_pdf_metadata_candidates_use_same_field_limits(
    key: str, field: MetadataField
) -> None:
    limit = MAX_CANDIDATE_LENGTHS[field]
    exact_value = "X" * limit

    exact = candidates_from_pdf_metadata({key: exact_value})
    over = candidates_from_pdf_metadata({key: exact_value + "X"})

    assert len(exact) == 1
    assert exact[0].field is field
    assert exact[0].value == exact_value
    assert exact[0].source is MetadataSource.PDF_METADATA
    assert exact[0].verification_status is VerificationStatus.UNVERIFIED
    assert over == ()


@pytest.mark.parametrize(
    "source",
    [MetadataSource.EMBEDDED_TEXT, MetadataSource.OCR],
)
def test_hundred_thousand_character_candidate_is_discarded(
    source: MetadataSource,
) -> None:
    raw_value = "SENSITIVE-SYNTHETIC-" + "X" * 100_000
    assert candidates_from_text(
        f"Title: {raw_value}", source=source, page_number=1
    ) == ()
    assert raw_value not in repr(
        candidates_from_text("Title: short", source=source, page_number=1)
    )


@pytest.mark.parametrize("key", ["title", "author"])
def test_hundred_thousand_character_pdf_metadata_is_discarded(key: str) -> None:
    raw_value = "SENSITIVE-SYNTHETIC-" + "X" * 100_000
    assert candidates_from_pdf_metadata({key: raw_value}) == ()


def test_rejected_long_value_never_enters_processing_result_or_log(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    raw_value = "SENSITIVE-SYNTHETIC-" + "X" * 100_000

    class Page:
        def get_text(self, *_args: object, **_kwargs: object) -> str:
            return f"Title: {raw_value}"

    class Document:
        page_count = 1
        metadata = {}

        def load_page(self, _index: int) -> Page:
            return Page()

    @contextmanager
    def validated(*_args: object, **_kwargs: object):
        yield SimpleNamespace(document=Document(), file_size_bytes=1, page_count=1)

    monkeypatch.setattr(pdf_processing, "open_validated_pdf", validated)
    result = pdf_processing.process_pdf_for_metadata("synthetic")

    assert result.candidates == ()
    assert raw_value not in repr(result)
    assert raw_value not in caplog.text


def test_conflicting_candidates_and_ambiguous_dates_remain_raw_and_unverified() -> None:
    candidates = candidates_from_text(
        "Nomor Dokumen: 000012\nTanggal: 03/04/25\nNomor Dokumen: 000013",
        source=MetadataSource.EMBEDDED_TEXT,
        page_number=1,
    )

    assert [candidate.value for candidate in candidates] == [
        "000012",
        "03/04/25",
        "000013",
    ]
    assert all(
        candidate.verification_status is VerificationStatus.UNVERIFIED
        for candidate in candidates
    )
