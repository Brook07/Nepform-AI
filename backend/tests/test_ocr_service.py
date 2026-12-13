"""Unit tests for OCR result adaptation without requiring model downloads."""

import numpy as np
import pytest

from app.services import ocr


def test_preserves_nepali_english_order_confidence_and_polygons(monkeypatch):
    class FakeEngine:
        def predict(self, image):
            assert image.shape == (40, 80, 3)
            return [{"res": {
                "rec_texts": ["नाम: नमुना", "Passport No: P123"],
                "rec_scores": [0.96, 0.31],
                "rec_polys": [
                    [[1, 2], [30, 2], [30, 12], [1, 12]],
                    [[2, 20], [42, 20], [42, 31], [2, 31]],
                ],
            }}]

    monkeypatch.setattr(ocr, "_get_ocr_engine", lambda: FakeEngine())
    result = ocr.extract_ocr_lines(np.zeros((40, 80, 3), dtype=np.uint8))
    assert [line.text for line in result] == ["नाम: नमुना", "Passport No: P123"]
    assert [line.low_confidence for line in result] == [False, True]
    assert result[1].confidence == 0.31
    assert result[0].bounding_box == [(1, 2), (30, 2), (30, 12), (1, 12)]


def test_normalizes_axis_aligned_rectangle_boxes():
    assert ocr._normalize_box([2, 3, 12, 23]) == [(2, 3), (12, 3), (12, 23), (2, 23)]
    assert ocr._normalize_box([1, 2]) is None


def test_invalid_image_array_is_rejected_before_engine_call(monkeypatch):
    monkeypatch.setattr(ocr, "_get_ocr_engine", lambda: pytest.fail("engine should not run"))
    with pytest.raises(ValueError, match="non-empty decoded image"):
        ocr.extract_ocr_lines(np.zeros((0, 0), dtype=np.uint8))


def test_inference_failure_is_wrapped_without_sensitive_payload(monkeypatch):
    class BrokenEngine:
        def predict(self, image):
            raise RuntimeError("private text should not enter public error")

    monkeypatch.setattr(ocr, "_get_ocr_engine", lambda: BrokenEngine())
    with pytest.raises(ocr.OCRProcessingError, match="PaddleOCR failed") as exc:
        ocr.extract_ocr_lines(np.zeros((10, 10, 3), dtype=np.uint8))
    assert "private text" not in str(exc.value)


def test_keeps_large_a4_dimensions_and_does_not_force_binarization(monkeypatch):
    from app.services.image_processing import preprocess_for_ocr
    import cv2

    source = np.full((3508, 2480, 3), 255, dtype=np.uint8)
    cv2.putText(source, "NIN 12345", (150, 250), cv2.FONT_HERSHEY_SIMPLEX, 2, (120, 120, 120), 2)
    encoded, data = cv2.imencode(".png", source)
    assert encoded
    processed = preprocess_for_ocr(data.tobytes(), "image/png", denoise=False, deskew=False)
    assert processed.shape == source.shape
    assert np.any((processed > 0) & (processed < 255))
