"""Tesseract result adaptation tests that do not require system OCR data."""

import sys
from types import SimpleNamespace

import numpy as np
import pytest

from app.services import ocr


def fake_tesseract(data, *, languages=("eng", "nep", "osd"), error=None):
    class TesseractNotFoundError(Exception):
        pass

    class TesseractError(Exception):
        pass

    def image_to_data(image, *, lang, config, output_type):
        assert lang == "nep+eng"
        assert config == "--psm 6"
        assert output_type == "dict"
        if error:
            raise error
        return data

    module = SimpleNamespace(
        Output=SimpleNamespace(DICT="dict"),
        TesseractNotFoundError=TesseractNotFoundError,
        TesseractError=TesseractError,
        get_languages=lambda config="": languages,
        image_to_data=image_to_data,
    )
    return module


def word_data(words, confidences, boxes, line_ids=None):
    line_ids = line_ids or [1] * len(words)
    return {
        "text": words,
        "conf": [str(value) for value in confidences],
        "left": [box[0] for box in boxes],
        "top": [box[1] for box in boxes],
        "width": [box[2] for box in boxes],
        "height": [box[3] for box in boxes],
        "page_num": [1] * len(words),
        "block_num": [1] * len(words),
        "par_num": [1] * len(words),
        "line_num": line_ids,
    }


def test_aggregates_nepali_and_english_word_data_into_lines(monkeypatch):
    data = word_data(
        ["नाम:", "जीवन", "बराल", "Passport", "No:", "P123", ""],
        [90, 80, 70, 95, 90, 60, -1],
        [(10, 10, 30, 12), (44, 10, 40, 12), (90, 10, 35, 12),
         (10, 40, 45, 12), (60, 40, 20, 12), (84, 40, 30, 12), (0, 0, 0, 0)],
        [1, 1, 1, 2, 2, 2, 2],
    )
    monkeypatch.setitem(sys.modules, "pytesseract", fake_tesseract(data))
    result = ocr.extract_ocr_lines(np.zeros((80, 180, 3), dtype=np.uint8))

    assert [line.text for line in result] == ["नाम: जीवन बराल", "Passport No: P123"]
    assert result[0].confidence == pytest.approx(0.8)
    assert result[0].low_confidence is False
    assert result[1].confidence == pytest.approx(0.8166666667)
    assert result[1].low_confidence is False
    assert result[0].bounding_box == [(10.0, 10.0), (125.0, 10.0), (125.0, 22.0), (10.0, 22.0)]


def test_preserves_line_when_tesseract_confidence_is_unavailable(monkeypatch):
    data = word_data(["नमस्कार"], [-1], [(2, 3, 40, 10)])
    monkeypatch.setitem(sys.modules, "pytesseract", fake_tesseract(data))
    result = ocr.extract_ocr_lines(np.zeros((20, 60), dtype=np.uint8))
    assert len(result) == 1
    assert result[0].confidence is None
    assert result[0].bounding_box == [(2.0, 3.0), (42.0, 3.0), (42.0, 13.0), (2.0, 13.0)]


def test_missing_nepali_language_data_has_clear_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "pytesseract", fake_tesseract({}, languages=("eng",)))
    with pytest.raises(ocr.OCRDependencyError, match="language data missing: nep"):
        ocr.extract_ocr_lines(np.zeros((10, 10, 3), dtype=np.uint8))


def test_missing_tesseract_binary_has_clear_error(monkeypatch):
    module = fake_tesseract({})
    module.get_languages = lambda config="": (_ for _ in ()).throw(module.TesseractNotFoundError())
    monkeypatch.setitem(sys.modules, "pytesseract", module)
    with pytest.raises(ocr.OCRDependencyError, match="Tesseract executable was not found"):
        ocr.extract_ocr_lines(np.zeros((10, 10, 3), dtype=np.uint8))


def test_invalid_image_array_is_rejected_before_tesseract(monkeypatch):
    monkeypatch.setitem(sys.modules, "pytesseract", SimpleNamespace(
        get_languages=lambda **kwargs: pytest.fail("Tesseract should not run")
    ))
    with pytest.raises(ValueError, match="non-empty decoded image"):
        ocr.extract_ocr_lines(np.zeros((0, 0), dtype=np.uint8))


def test_tesseract_failure_does_not_expose_recognized_content(monkeypatch):
    module = fake_tesseract({}, error=RuntimeError("private text"))
    monkeypatch.setitem(sys.modules, "pytesseract", module)
    with pytest.raises(ocr.OCRProcessingError, match="Tesseract failed") as error:
        ocr.extract_ocr_lines(np.zeros((10, 10, 3), dtype=np.uint8))
    assert "private text" not in str(error.value)


def test_keeps_large_a4_dimensions_and_does_not_force_binarization():
    from app.services.image_processing import preprocess_for_ocr
    import cv2

    source = np.full((3508, 2480, 3), 255, dtype=np.uint8)
    cv2.putText(source, "NIN 12345", (150, 250), cv2.FONT_HERSHEY_SIMPLEX, 2, (120, 120, 120), 2)
    encoded, data = cv2.imencode(".png", source)
    assert encoded
    processed = preprocess_for_ocr(data.tobytes(), "image/png", denoise=False, deskew=False)
    assert processed.shape == source.shape
    assert np.any((processed > 0) & (processed < 255))
