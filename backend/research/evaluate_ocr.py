"""Evaluate real PaddleOCR output against a private local transcription.

Only aggregate counts and error rates are written to the result JSON. OCR text
and the reference transcription are printed only when explicitly requested and
are never copied into the result file.
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.services.image_processing import (  # noqa: E402
    _deskew,
    decode_and_preprocess,
)
from app.services.ocr import extract_text  # noqa: E402


def _normalize(text: str) -> str:
    """Apply conservative Unicode and whitespace normalization for scoring."""
    normalized = unicodedata.normalize("NFC", text).casefold()
    return " ".join(normalized.split())


def edit_distance(reference: Sequence[str], prediction: Sequence[str]) -> int:
    """Return Levenshtein distance using O(len(prediction)) memory."""
    previous = list(range(len(prediction) + 1))
    for ref_index, ref_item in enumerate(reference, start=1):
        current = [ref_index]
        for pred_index, pred_item in enumerate(prediction, start=1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[pred_index] + 1,
                    previous[pred_index - 1] + (ref_item != pred_item),
                )
            )
        previous = current
    return previous[-1]


def score(reference: str, prediction: str, *, mode: str) -> dict[str, int | float | str]:
    """Calculate CER/WER and counts without retaining either input string."""
    ref_text = _normalize(reference)
    pred_text = _normalize(prediction)
    ref_chars = list(ref_text)
    pred_chars = list(pred_text)
    ref_words = ref_text.split()
    pred_words = pred_text.split()
    char_edits = edit_distance(ref_chars, pred_chars)
    word_edits = edit_distance(ref_words, pred_words)
    return {
        "mode": mode,
        "cer": char_edits / max(len(ref_chars), 1),
        "wer": word_edits / max(len(ref_words), 1),
        "character_edits": char_edits,
        "word_edits": word_edits,
        "reference_characters": len(ref_chars),
        "predicted_characters": len(pred_chars),
        "reference_words": len(ref_words),
        "predicted_words": len(pred_words),
    }


def _read_reference(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def _decode_image(path: Path) -> tuple[bytes, str]:
    data = path.read_bytes()
    if path.suffix.lower() in {".jpg", ".jpeg"}:
        content_type = "image/jpeg"
    elif path.suffix.lower() == ".png":
        content_type = "image/png"
    else:
        raise ValueError("Image must be a JPEG or PNG")
    return data, content_type


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument(
        "--ground-truth",
        type=Path,
        required=True,
        help="UTF-8 reference transcription; keep this file private and outside Git.",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--compare-preprocessing",
        action="store_true",
        help="Score the original image and each OpenCV preprocessing stage.",
    )
    parser.add_argument(
        "--print-text",
        action="store_true",
        help="Print OCR lines to stdout; result JSON never contains text.",
    )
    args = parser.parse_args()

    image_bytes, content_type = _decode_image(args.image)
    processed = decode_and_preprocess(image_bytes, content_type)
    modes = [("opencv_preprocessed", processed)]
    if args.compare_preprocessing:
        original = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
        if original is None:
            raise ValueError("OpenCV could not decode the input image")
        gray = cv2.cvtColor(original, cv2.COLOR_BGR2GRAY)
        denoised = cv2.medianBlur(gray, 3)
        thresholded = cv2.threshold(
            denoised, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
        )[1]
        deskewed = _deskew(thresholded)
        modes = [
            ("original", original),
            ("grayscale", cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)),
            ("median_denoised", cv2.cvtColor(denoised, cv2.COLOR_GRAY2BGR)),
            ("otsu_thresholded", cv2.cvtColor(thresholded, cv2.COLOR_GRAY2BGR)),
            ("deskewed", cv2.cvtColor(deskewed, cv2.COLOR_GRAY2BGR)),
            ("opencv_preprocessed", processed),
        ]

    reference = _read_reference(args.ground_truth)
    results = []
    for mode, image in modes:
        lines = extract_text(image)
        prediction = "\n".join(lines)
        results.append(score(reference, prediction, mode=mode))
        if args.print_text:
            print(f"\n[{mode}] actual PaddleOCR output:")
            for line in lines:
                print(line)

    import paddle

    report = {
        "sample_id": "synthetic_citizenship_001",
        "engine": "PaddleOCR",
        "engine_version": "3.2.0",
        "paddlepaddle_version": paddle.__version__,
        "opencv_version": cv2.__version__,
        "language_code": "ne",
        "detector_model": "PP-OCRv3_mobile_det",
        "recognition_model": "devanagari_PP-OCRv3_mobile_rec",
        "timestamp_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "text_persisted": False,
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
