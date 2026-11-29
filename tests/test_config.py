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


def test_environment_can_configure_limits_and_storage_roots(
    tmp_path: Path,
) -> None:
    archive_root = tmp_path / "archive"
    output_root = tmp_path / "output"
    settings = Settings.from_environment(
        {
            "SMART_PDF_ARCHIVE_MAX_PDF_SIZE_MB": "25",
            "SMART_PDF_ARCHIVE_MAX_PDF_PAGES": "120",
            "SMART_PDF_ARCHIVE_ROOT": str(archive_root),
            "SMART_PDF_MANAGED_OUTPUT_ROOT": str(output_root),
        }
    )

    assert settings.max_pdf_size_mb == 25
    assert settings.max_pdf_pages == 120
    assert settings.archive_root == archive_root
    assert settings.managed_output_root == output_root


@pytest.mark.parametrize("value", ["0", "-1", "many"])
def test_environment_rejects_invalid_pdf_limits(value: str) -> None:
    with pytest.raises(ValueError):
        Settings.from_environment({"SMART_PDF_ARCHIVE_MAX_PDF_SIZE_MB": value})


def test_storage_roots_must_be_absolute_and_distinct(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="absolute path"):
        Settings(archive_root=Path("relative/archive"))

    shared_root = tmp_path / "shared"
    with pytest.raises(ValueError, match="identical or nested"):
        Settings(
            archive_root=shared_root,
            managed_output_root=shared_root,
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
    "archive_is_nested",
    [False, True],
)
def test_storage_roots_must_not_overlap_through_nesting(
    tmp_path: Path, archive_is_nested: bool
) -> None:
    archive_root = tmp_path / "archive"
    output_root = archive_root / "output"
    if archive_is_nested:
        archive_root, output_root = output_root, archive_root

    with pytest.raises(ValueError, match="identical or nested"):
        Settings(
            archive_root=archive_root,
            managed_output_root=output_root,
        )


def test_valid_non_overlapping_configuration_remains_supported(
    tmp_path: Path,
) -> None:
    archive_root = tmp_path / "archive"
    output_root = tmp_path / "output"
    settings = Settings(
        max_pdf_size_mb=25,
        max_pdf_pages=120,
        ocr_languages=("ind", "eng"),
        archive_root=archive_root,
        managed_output_root=output_root,
    )

    assert settings.max_pdf_size_mb == 25
    assert settings.max_pdf_pages == 120
    assert settings.ocr_languages == ("ind", "eng")
    assert settings.archive_root == archive_root
    assert settings.managed_output_root == output_root


def test_configuring_roots_does_not_create_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_if_directory_created(*args: object, **kwargs: object) -> None:
        raise AssertionError("Configuration must not create directories.")

    monkeypatch.setattr(Path, "mkdir", fail_if_directory_created)
    Settings.from_environment(
        {
            "SMART_PDF_ARCHIVE_ROOT": str(tmp_path / "archive"),
            "SMART_PDF_MANAGED_OUTPUT_ROOT": str(tmp_path / "output"),
        }
    )
