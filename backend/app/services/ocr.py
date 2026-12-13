"""PaddleOCR adapter for Nepali and English document text."""

from functools import lru_cache

import numpy as np

from app.schemas.citizenship import OCRLine


class OCRDependencyError(RuntimeError):
    """Raised when the PaddleOCR inference dependencies are unavailable."""


class OCRProcessingError(RuntimeError):
    """Raised when PaddleOCR fails while processing an image."""


@lru_cache(maxsize=1)
def _get_ocr_engine():
    try:
        from paddleocr import PaddleOCR
    except ImportError as exc:
        raise OCRDependencyError(
            "PaddleOCR or its inference engine is missing. Install backend/requirements.txt and backend/requirements-ocr.txt."
        ) from exc

    try:
        return PaddleOCR(
            lang="ne",
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )
    except Exception as exc:
        raise OCRDependencyError(
            "PaddleOCR could not initialize. Check the PaddlePaddle inference installation."
        ) from exc


def extract_text(image: np.ndarray) -> list[str]:
    """Recognize text lines while retaining PaddleOCR reading order."""
    return [line.text for line in extract_ocr_lines(image)]


def extract_ocr_lines(image: np.ndarray) -> list[OCRLine]:
    """Return OCR lines in Paddle's reading order, preserving scores and boxes.

    Low-confidence text is retained and marked for review; coordinates refer to
    the supplied image, which should remain available to the caller unchanged.
    """
    if not isinstance(image, np.ndarray) or image.ndim not in {2, 3} or image.size == 0:
        raise ValueError("OCR input must be a non-empty decoded image array")
    try:
        results = _get_ocr_engine().predict(image)
    except OCRDependencyError:
        raise
    except Exception as exc:
        raise OCRProcessingError("PaddleOCR failed while recognizing the document image") from exc
    lines: list[OCRLine] = []
    for result in results:
        payload = result.get("res", result) if isinstance(result, dict) else result
        texts = payload.get("rec_texts", []) if isinstance(payload, dict) else []
        scores = payload.get("rec_scores", []) if isinstance(payload, dict) else []
        boxes = payload.get("rec_polys", payload.get("dt_polys", payload.get("rec_boxes", []))) if isinstance(payload, dict) else []
        for index, text in enumerate(texts):
            if not isinstance(text, str) or not text.strip():
                continue
            confidence = None
            if index < len(scores):
                numeric_score = float(scores[index])
                if np.isfinite(numeric_score) and 0 <= numeric_score <= 1:
                    confidence = numeric_score
            bounding_box = _normalize_box(boxes[index]) if index < len(boxes) else None
            lines.append(OCRLine(text=text.strip(), confidence=confidence, bounding_box=bounding_box))
    return lines


def _normalize_box(box: object) -> list[tuple[float, float]] | None:
    """Normalize Paddle polygon or rectangle output to corner coordinates."""
    try:
        points = np.asarray(box, dtype=float)
        if points.shape == (4,):
            x1, y1, x2, y2 = points.tolist()
            points = np.asarray([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=float)
        if points.ndim != 2 or points.shape[1] != 2 or len(points) < 3:
            return None
        if not np.isfinite(points).all():
            return None
        return [(float(x), float(y)) for x, y in points]
    except (TypeError, ValueError):
        return None
