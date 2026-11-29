"""Tests for safe application configuration defaults and validation."""

from pathlib import Path

import pytest

from smart_pdf_archive.config import DEFAULT_SETTINGS, Settings


def test_default_settings_match_approved_v1_baseline() -> None:
    assert DEFAULT_SETTINGS.max_pdf_size_mb == 50
    assert DEFAULT_SETTINGS.max_pdf_pages == 500
    assert DEFAULT_SETTINGS.ocr_languages == ("ind", "eng")
    assert DEFAULT_SETTINGS.archive_root is None
    assert DEFAULT_SETTINGS.managed_output_root is None


def test_environment_can_configure_limits_and_storage_roots() -> None:
    settings = Settings.from_environment(
        {
            "SMART_PDF_ARCHIVE_MAX_PDF_SIZE_MB": "25",
            "SMART_PDF_ARCHIVE_MAX_PDF_PAGES": "120",
            "SMART_PDF_ARCHIVE_ROOT": "C:/SmartPdfArchiveConfigTest/archive",
            "SMART_PDF_MANAGED_OUTPUT_ROOT": "C:/SmartPdfArchiveConfigTest/output",
        }
    )

    assert settings.max_pdf_size_mb == 25
    assert settings.max_pdf_pages == 120
    assert settings.archive_root == Path("C:/SmartPdfArchiveConfigTest/archive")
    assert settings.managed_output_root == Path("C:/SmartPdfArchiveConfigTest/output")


@pytest.mark.parametrize("value", ["0", "-1", "many"])
def test_environment_rejects_invalid_pdf_limits(value: str) -> None:
    with pytest.raises(ValueError):
        Settings.from_environment({"SMART_PDF_ARCHIVE_MAX_PDF_SIZE_MB": value})


def test_storage_roots_must_be_absolute_and_distinct() -> None:
    with pytest.raises(ValueError, match="absolute path"):
        Settings(archive_root=Path("relative/archive"))

    with pytest.raises(ValueError, match="identical or nested"):
        Settings(
            archive_root=Path("C:/SmartPdfArchiveConfigTest/shared"),
            managed_output_root=Path("C:/SmartPdfArchiveConfigTest/shared"),
        )


@pytest.mark.parametrize(
    "languages",
    [
        ("ind", 1),
        ("ind", None),
        (["ind"],),
    ],
)
def test_ocr_language_entries_must_be_strings(languages: tuple[object, ...]) -> None:
    with pytest.raises(ValueError):
        Settings(ocr_languages=languages)


@pytest.mark.parametrize(
    ("archive_root", "output_root"),
    [
        (
            "C:/SmartPdfArchiveConfigTest/archive",
            "C:/SmartPdfArchiveConfigTest/archive/output",
        ),
        (
            "C:/SmartPdfArchiveConfigTest/archive/output",
            "C:/SmartPdfArchiveConfigTest/archive",
        ),
    ],
)
def test_storage_roots_must_not_overlap_through_nesting(
    archive_root: str, output_root: str
) -> None:
    with pytest.raises(ValueError, match="identical or nested"):
        Settings(
            archive_root=Path(archive_root),
            managed_output_root=Path(output_root),
        )


def test_valid_non_overlapping_configuration_remains_supported() -> None:
    settings = Settings(
        max_pdf_size_mb=25,
        max_pdf_pages=120,
        ocr_languages=("ind", "eng"),
        archive_root=Path("C:/SmartPdfArchiveConfigTest/archive"),
        managed_output_root=Path("C:/SmartPdfArchiveConfigTest/output"),
    )

    assert settings.max_pdf_size_mb == 25
    assert settings.max_pdf_pages == 120
    assert settings.ocr_languages == ("ind", "eng")
    assert settings.archive_root == Path("C:/SmartPdfArchiveConfigTest/archive")
    assert settings.managed_output_root == Path("C:/SmartPdfArchiveConfigTest/output")


def test_configuring_roots_does_not_create_directories(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_directory_created(*args: object, **kwargs: object) -> None:
        raise AssertionError("Configuration must not create directories.")

    monkeypatch.setattr(Path, "mkdir", fail_if_directory_created)
    Settings.from_environment(
        {
            "SMART_PDF_ARCHIVE_ROOT": "C:/SmartPdfArchiveConfigTest/archive",
            "SMART_PDF_MANAGED_OUTPUT_ROOT": "C:/SmartPdfArchiveConfigTest/output",
        }
    )
