"""OCR adapter tests, including a real local Tesseract integration case."""

from __future__ import annotations

import hashlib
import builtins
import sys
import types

import pytest

from smart_pdf_archive.metadata import MetadataField, MetadataSource
from smart_pdf_archive.ocr import (
    OCR_LANGUAGES,
    OCRError,
    OCRErrorCode,
    ensure_ocr_available,
)


def test_ocr_configuration_uses_both_approved_languages_and_limits() -> None:
    from smart_pdf_archive import ocr

    assert OCR_LANGUAGES == "ind+eng"
    assert ocr.OCR_DPI == 150
    assert ocr.MAX_OCR_DIMENSION_PX == 4096
    assert ocr.MAX_OCR_PIXELS == 12_000_000
    assert ocr.OCR_PAGE_TIMEOUT_SECONDS == 30
    assert ocr.OCR_DOCUMENT_TIMEOUT_SECONDS == 900


def test_missing_python_ocr_dependencies_are_reported_safely(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def blocked_import(name: str, *args: object, **kwargs: object) -> object:
        if name == "pytesseract":
            raise ImportError("synthetic missing dependency")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked_import)
    with pytest.raises(OCRError) as caught:
        ensure_ocr_available()
    assert caught.value.code == OCRErrorCode.DEPENDENCY_MISSING


@pytest.mark.parametrize(
    ("language_result", "expected_code"),
    [
        (RuntimeError("synthetic executable unavailable"), OCRErrorCode.TESSERACT_MISSING),
        ({"eng"}, OCRErrorCode.LANGUAGE_DATA_MISSING),
    ],
)
def test_tesseract_and_language_readiness_errors_are_structured(
    monkeypatch: pytest.MonkeyPatch,
    language_result: object,
    expected_code: str,
) -> None:
    pil_module = types.ModuleType("PIL")
    pil_module.Image = object()
    pytesseract_module = types.ModuleType("pytesseract")
    fitz_module = types.ModuleType("fitz")

    def get_languages(*, config: str) -> object:
        if isinstance(language_result, Exception):
            raise language_result
        return language_result

    pytesseract_module.get_languages = get_languages
    monkeypatch.setitem(sys.modules, "PIL", pil_module)
    monkeypatch.setitem(sys.modules, "pytesseract", pytesseract_module)
    monkeypatch.setitem(sys.modules, "fitz", fitz_module)
    with pytest.raises(OCRError) as caught:
        ensure_ocr_available()
    assert caught.value.code == expected_code


def test_render_bounds_reject_oversized_page_before_render() -> None:
    from smart_pdf_archive.ocr import _image_bounds

    class Rect:
        width = 2500
        height = 2500

    class Page:
        rect = Rect()

    with pytest.raises(OCRError) as caught:
        _image_bounds(Page())
    assert caught.value.code == OCRErrorCode.RENDER_LIMIT_EXCEEDED


@pytest.mark.parametrize(("pixels", "accepted"), [(4096, True), (4097, False)])
def test_exact_dimension_limit_and_one_pixel_over(pixels: int, accepted: bool) -> None:
    from smart_pdf_archive.ocr import _image_bounds

    class Rect:
        width = pixels * 72 / 150
        height = 72

    class Page:
        rect = Rect()

    if accepted:
        assert _image_bounds(Page())[0] == 4096
    else:
        with pytest.raises(OCRError) as caught:
            _image_bounds(Page())
        assert caught.value.code == OCRErrorCode.RENDER_LIMIT_EXCEEDED


def test_render_bounds_accept_exact_dimension_and_pixel_limits() -> None:
    from smart_pdf_archive.ocr import _image_bounds

    class Rect:
        width = 1440  # 3,000 pixels at 150 DPI
        height = 1920  # 4,000 pixels; exactly 12 megapixels total

    class Page:
        rect = Rect()

    assert _image_bounds(Page()) == (3000, 4000)


def test_render_bounds_reject_one_pixel_above_area_limit() -> None:
    from smart_pdf_archive.ocr import _image_bounds

    class Rect:
        width = 3001 * 72 / 150
        height = 4000 * 72 / 150

    class Page:
        rect = Rect()

    with pytest.raises(OCRError) as caught:
        _image_bounds(Page())
    assert caught.value.code == OCRErrorCode.RENDER_LIMIT_EXCEEDED


def test_rejects_oversized_page_before_raster_allocation() -> None:
    from smart_pdf_archive import ocr

    rendered: list[bool] = []

    class Rect:
        width = 4097 * 72 / 150
        height = 1

    class Page:
        rect = Rect()

        def get_pixmap(self, **_kwargs: object) -> object:
            rendered.append(True)
            raise AssertionError("Oversized page must not be rendered")

    with pytest.raises(OCRError) as caught:
        ocr.recognize_page(Page())
    assert caught.value.code == OCRErrorCode.RENDER_LIMIT_EXCEEDED
    assert rendered == []


@pytest.mark.parametrize(("requested_timeout", "expected_timeout"), [(12, 12.0), (900, 30)])
def test_ocr_call_uses_local_languages_timeout_and_closes_image(
    monkeypatch: pytest.MonkeyPatch,
    requested_timeout: int,
    expected_timeout: float,
) -> None:
    from smart_pdf_archive import ocr

    closed: list[bool] = []
    calls: list[dict[str, object]] = []

    class Image:
        def close(self) -> None:
            closed.append(True)

    image_module = types.ModuleType("PIL.Image")
    image_module.frombuffer = lambda *args: Image()
    pil_module = types.ModuleType("PIL")
    pil_module.Image = image_module
    pytesseract_module = types.ModuleType("pytesseract")
    pytesseract_module.Output = types.SimpleNamespace(DICT="dict")

    def image_to_data(image: object, **kwargs: object) -> dict[str, list[object]]:
        calls.append(kwargs)
        return {
            "text": ["NOMOR", "000731"],
            "block_num": [1, 1],
            "par_num": [1, 1],
            "line_num": [1, 1],
            "conf": ["90", "80"],
        }

    pytesseract_module.image_to_data = image_to_data
    fitz_module = types.ModuleType("fitz")
    fitz_module.csGRAY = "gray"
    monkeypatch.setitem(sys.modules, "PIL", pil_module)
    monkeypatch.setitem(sys.modules, "PIL.Image", image_module)
    monkeypatch.setitem(sys.modules, "pytesseract", pytesseract_module)
    monkeypatch.setitem(sys.modules, "fitz", fitz_module)

    class Rect:
        width = 72
        height = 72

    class Pixmap:
        width = 150
        height = 150
        samples_mv = memoryview(bytes(150 * 150))

    class Page:
        rect = Rect()

        def get_pixmap(self, **kwargs: object) -> Pixmap:
            assert kwargs == {"dpi": 150, "colorspace": "gray", "alpha": False}
            return Pixmap()

    result = ocr.recognize_page(Page(), timeout_seconds=requested_timeout)
    assert result.text == "NOMOR 000731"
    assert result.line_confidences[0][0] == "NOMOR 000731"
    assert result.line_confidences[0][1] == pytest.approx(0.85)
    assert len(calls) == 1
    assert calls[0]["lang"] == "ind+eng"
    assert calls[0]["output_type"] == "dict"
    assert 0 < calls[0]["timeout"] <= expected_timeout
    assert calls[0]["timeout"] == pytest.approx(expected_timeout, abs=1e-3)
    assert closed == [True]


def test_ocr_timeout_is_mapped_and_image_still_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    from smart_pdf_archive import ocr

    closed: list[bool] = []

    class Image:
        def close(self) -> None:
            closed.append(True)

    image_module = types.ModuleType("PIL.Image")
    image_module.frombuffer = lambda *args: Image()
    pil_module = types.ModuleType("PIL")
    pil_module.Image = image_module
    pytesseract_module = types.ModuleType("pytesseract")
    pytesseract_module.Output = types.SimpleNamespace(DICT="dict")
    pytesseract_module.image_to_data = lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("synthetic timeout detail"))
    fitz_module = types.ModuleType("fitz")
    fitz_module.csGRAY = "gray"
    monkeypatch.setitem(sys.modules, "PIL", pil_module)
    monkeypatch.setitem(sys.modules, "PIL.Image", image_module)
    monkeypatch.setitem(sys.modules, "pytesseract", pytesseract_module)
    monkeypatch.setitem(sys.modules, "fitz", fitz_module)

    class Rect:
        width = 72
        height = 72

    class Pixmap:
        width = 150
        height = 150
        samples_mv = memoryview(bytes(150 * 150))

    class Page:
        rect = Rect()

        def get_pixmap(self, **kwargs: object) -> Pixmap:
            return Pixmap()

    with pytest.raises(OCRError) as caught:
        ocr.recognize_page(Page())
    assert caught.value.code == OCRErrorCode.PAGE_TIMEOUT
    assert "synthetic timeout detail" not in str(caught.value)
    assert closed == [True]


@pytest.mark.parametrize(
    ("render_finishes_at", "expected_error", "expected_ocr_timeout"),
    [
        (9.0, None, 1.0),
        (10.0, OCRErrorCode.OCR_BUDGET_EXCEEDED, None),
        (11.0, OCRErrorCode.OCR_BUDGET_EXCEEDED, None),
    ],
)
def test_render_time_is_subtracted_before_starting_ocr(
    monkeypatch: pytest.MonkeyPatch,
    render_finishes_at: float,
    expected_error: str | None,
    expected_ocr_timeout: float | None,
) -> None:
    from smart_pdf_archive import ocr

    now = [0.0]
    ocr_timeouts: list[float] = []

    class Image:
        def close(self) -> None:
            pass

    image_module = types.ModuleType("PIL.Image")
    image_module.frombuffer = lambda *args: Image()
    pil_module = types.ModuleType("PIL")
    pil_module.Image = image_module
    pytesseract_module = types.ModuleType("pytesseract")
    pytesseract_module.Output = types.SimpleNamespace(DICT="dict")

    def image_to_data(_image: object, **kwargs: object) -> dict[str, list[object]]:
        ocr_timeouts.append(kwargs["timeout"])
        return {"text": [], "block_num": [], "par_num": [], "line_num": [], "conf": []}

    pytesseract_module.image_to_data = image_to_data
    fitz_module = types.ModuleType("fitz")
    fitz_module.csGRAY = "gray"
    monkeypatch.setitem(sys.modules, "PIL", pil_module)
    monkeypatch.setitem(sys.modules, "PIL.Image", image_module)
    monkeypatch.setitem(sys.modules, "pytesseract", pytesseract_module)
    monkeypatch.setitem(sys.modules, "fitz", fitz_module)

    class Rect:
        width = 72
        height = 72

    class Pixmap:
        width = 150
        height = 150
        samples_mv = memoryview(bytes(150 * 150))

    class Page:
        rect = Rect()

        def get_pixmap(self, **_kwargs: object) -> Pixmap:
            now[0] = render_finishes_at
            return Pixmap()

    if expected_error:
        with pytest.raises(OCRError) as caught:
            ocr.recognize_page(
                Page(),
                timeout_seconds=30,
                document_deadline=10,
                page_deadline=30,
                clock=lambda: now[0],
            )
        assert caught.value.code == expected_error
    else:
        ocr.recognize_page(
            Page(),
            timeout_seconds=30,
            document_deadline=10,
            page_deadline=30,
            clock=lambda: now[0],
        )

    assert ocr_timeouts == ([] if expected_ocr_timeout is None else [expected_ocr_timeout])


def test_real_tesseract_ind_eng_ocr_on_synthetic_pdf(tmp_path) -> None:
    fitz = pytest.importorskip("fitz")
    pytest.importorskip("PIL")
    pytest.importorskip("pytesseract")
    try:
        ensure_ocr_available()
    except OCRError as error:
        pytest.skip(f"Local Tesseract OCR unavailable: {error.code}")

    from smart_pdf_archive.pdf_processing import process_pdf_for_metadata

    source = tmp_path / "synthetic_scanned.pdf"
    vector = fitz.open()
    try:
        page = vector.new_page(width=612, height=792)
        page.insert_text((70, 150), "NOMOR DOKUMEN: 000731", fontsize=30, fontname="helv")
        pixmap = page.get_pixmap(dpi=150, colorspace=fitz.csGRAY, alpha=False)
        png = pixmap.tobytes("png")
    finally:
        vector.close()
    scanned = fitz.open()
    try:
        page = scanned.new_page(width=612, height=792)
        page.insert_image(page.rect, stream=png)
        scanned.save(source)
    finally:
        scanned.close()

    original_digest = hashlib.sha256(source.read_bytes()).hexdigest()
    result = process_pdf_for_metadata(source)
    number = next((candidate for candidate in result.candidates if candidate.field is MetadataField.DOCUMENT_NUMBER), None)
    assert number is not None
    assert number.value == "000731"
    assert number.source is MetadataSource.OCR
    assert number.page_number == 1
    assert "NOMOR DOKUMEN" not in repr(result)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original_digest
