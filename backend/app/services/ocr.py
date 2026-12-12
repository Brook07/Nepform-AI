"""PaddleOCR adapter for Nepali and English document text."""

from functools import lru_cache

import numpy as np

from app.schemas.citizenship import OCRLine


class OCRDependencyError(RuntimeError):
    """Raised when the PaddleOCR inference dependencies are unavailable."""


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
    """Return text and available OCR confidence without fabricating scores."""
    results = _get_ocr_engine().predict(image)
    lines: list[OCRLine] = []
    for result in results:
        payload = result.get("res", result) if isinstance(result, dict) else result
        texts = payload.get("rec_texts", []) if isinstance(payload, dict) else []
        scores = payload.get("rec_scores", []) if isinstance(payload, dict) else []
        for index, text in enumerate(texts):
            if not isinstance(text, str) or not text.strip():
                continue
            confidence = None
            if index < len(scores):
                numeric_score = float(scores[index])
                if np.isfinite(numeric_score) and 0 <= numeric_score <= 1:
                    confidence = numeric_score
            lines.append(OCRLine(text=text.strip(), confidence=confidence))
    return lines
