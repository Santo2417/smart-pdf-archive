"""Validated application settings; importing this module has no filesystem effects."""

from __future__ import annotations

import ntpath
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

DEFAULT_MAX_PDF_SIZE_MB = 50
DEFAULT_MAX_PDF_PAGES = 500
DEFAULT_OCR_LANGUAGES = ("ind", "eng")
SUPPORTED_OCR_LANGUAGES = frozenset(DEFAULT_OCR_LANGUAGES)


def _positive_integer(value: str | None, *, name: str, default: int) -> int:
    if value is None:
        return default
    try:
        parsed = int(value.strip())
    except (AttributeError, ValueError) as error:
        raise ValueError(f"{name} must be a positive integer.") from error
    if parsed <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return parsed


def _configured_path(value: str | Path | None, *, name: str) -> Path | None:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        raise ValueError(f"{name} must be an absolute path when configured.")
    try:
        path = Path(value).expanduser()
    except (TypeError, OSError) as error:
        raise ValueError(f"{name} must be an absolute path when configured.") from error
    if not path.is_absolute():
        raise ValueError(f"{name} must be an absolute path when configured.")
    return path


@dataclass(frozen=True)
class Settings:
    """Validated defaults and optional user-configured storage roots.

    Set storage roots with ``SMART_PDF_ARCHIVE_ROOT`` and
    ``SMART_PDF_MANAGED_OUTPUT_ROOT``. No directories are created or checked
    for existence while settings are constructed. Root separation is checked
    lexically; filesystem containment and symlink aliases are Phase 3 concerns.
    """

    max_pdf_size_mb: int = DEFAULT_MAX_PDF_SIZE_MB
    max_pdf_pages: int = DEFAULT_MAX_PDF_PAGES
    ocr_languages: tuple[str, ...] = DEFAULT_OCR_LANGUAGES
    archive_root: Path | None = None
    managed_output_root: Path | None = None

    def __post_init__(self) -> None:
        for name in ("max_pdf_size_mb", "max_pdf_pages"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer.")

        if isinstance(self.ocr_languages, str):
            raise ValueError(
                "ocr_languages must be a tuple of supported language codes."
            )
        try:
            languages = tuple(self.ocr_languages)
        except TypeError as error:
            raise ValueError(
                "ocr_languages must be a tuple of supported language codes."
            ) from error
        if any(not isinstance(language, str) for language in languages):
            raise ValueError("ocr_languages entries must be strings.")
        if (
            not languages
            or len(set(languages)) != len(languages)
            or any(language not in SUPPORTED_OCR_LANGUAGES for language in languages)
        ):
            raise ValueError(
                "ocr_languages must contain unique supported language codes."
            )
        object.__setattr__(self, "ocr_languages", languages)

        archive_root = _configured_path(self.archive_root, name="archive_root")
        output_root = _configured_path(
            self.managed_output_root, name="managed_output_root"
        )
        if archive_root is not None and output_root is not None:
            archive_key = ntpath.normcase(ntpath.normpath(str(archive_root)))
            output_key = ntpath.normcase(ntpath.normpath(str(output_root)))
            try:
                common_root = ntpath.commonpath((archive_key, output_key))
            except ValueError:
                common_root = None
            if common_root in (archive_key, output_key):
                raise ValueError(
                    "archive_root and managed_output_root must not be "
                    "identical or nested."
                )
        object.__setattr__(self, "archive_root", archive_root)
        object.__setattr__(self, "managed_output_root", output_root)

    @classmethod
    def from_environment(cls, environ: Mapping[str, str] | None = None) -> Settings:
        """Load optional limits and storage roots from environment variables."""
        values = os.environ if environ is None else environ
        return cls(
            max_pdf_size_mb=_positive_integer(
                values.get("SMART_PDF_ARCHIVE_MAX_PDF_SIZE_MB"),
                name="SMART_PDF_ARCHIVE_MAX_PDF_SIZE_MB",
                default=DEFAULT_MAX_PDF_SIZE_MB,
            ),
            max_pdf_pages=_positive_integer(
                values.get("SMART_PDF_ARCHIVE_MAX_PDF_PAGES"),
                name="SMART_PDF_ARCHIVE_MAX_PDF_PAGES",
                default=DEFAULT_MAX_PDF_PAGES,
            ),
            archive_root=values.get("SMART_PDF_ARCHIVE_ROOT"),
            managed_output_root=values.get("SMART_PDF_MANAGED_OUTPUT_ROOT"),
        )


DEFAULT_SETTINGS = Settings()
