"""Local Nepali/English OCR adapter using the Tesseract executable."""

from collections import OrderedDict
from typing import Any

import numpy as np

from app.schemas.citizenship import OCRLine


class OCRDependencyError(RuntimeError):
    """Raised when Tesseract or its requested language data is unavailable."""


class OCRProcessingError(RuntimeError):
    """Raised when Tesseract cannot process a decoded image."""


def extract_text(image: np.ndarray) -> list[str]:
    """Return recognized lines in Tesseract reading order."""
    return [line.text for line in extract_ocr_lines(image)]


def extract_ocr_lines(image: np.ndarray) -> list[OCRLine]:
    """Recognize Nepali and English, aggregating Tesseract word data into lines.

    Confidence values are normalized from Tesseract's 0–100 scale to 0–1.
    Bounding boxes are the union of each line's word boxes.
    """
    if not isinstance(image, np.ndarray) or image.ndim not in {2, 3} or image.size == 0:
        raise ValueError("OCR input must be a non-empty decoded image array")

    try:
        import pytesseract
        from pytesseract import Output
    except ImportError as exc:
        raise OCRDependencyError(
            "pytesseract is missing. Activate the backend environment and install backend/requirements-ocr.txt."
        ) from exc

    try:
        languages = set(pytesseract.get_languages(config=""))
    except pytesseract.TesseractNotFoundError as exc:
        raise OCRDependencyError(
            "Tesseract executable was not found. Install the system package `tesseract` and restart the backend."
        ) from exc
    except Exception as exc:
        raise OCRDependencyError(
            "Could not inspect Tesseract language data. Install Tesseract and its nep and eng language packages."
        ) from exc

    missing_languages = {"nep", "eng"} - languages
    if missing_languages:
        missing = ", ".join(sorted(missing_languages))
        raise OCRDependencyError(
            f"Tesseract language data missing: {missing}. Install the nep and eng Tesseract language data packages."
        )

    try:
        data = pytesseract.image_to_data(
            image,
            lang="nep+eng",
            config="--psm 6",
            output_type=Output.DICT,
        )
    except pytesseract.TesseractNotFoundError as exc:
        raise OCRDependencyError(
            "Tesseract executable was not found. Install the system package `tesseract` and restart the backend."
        ) from exc
    except pytesseract.TesseractError as exc:
        detail = str(exc).casefold()
        if "traineddata" in detail or "language" in detail or "data file" in detail:
            raise OCRDependencyError(
                "Tesseract could not load nep+eng language data. Install both language packages and check TESSDATA_PREFIX."
            ) from exc
        raise OCRProcessingError("Tesseract failed while recognizing the image.") from exc
    except Exception as exc:
        raise OCRProcessingError("Tesseract failed while recognizing the image.") from exc

    groups: OrderedDict[tuple[str, ...], dict[str, Any]] = OrderedDict()
    required = ("text", "conf", "left", "top", "width", "height", "page_num", "block_num", "par_num", "line_num")
    if any(key not in data for key in required):
        raise OCRProcessingError("Tesseract returned incomplete word-level data.")

    for index, raw_word in enumerate(data["text"]):
        word = str(raw_word).strip()
        if not word:
            continue
        try:
            confidence_percent = float(data["conf"][index])
            left = int(data["left"][index])
            top = int(data["top"][index])
            width = int(data["width"][index])
            height = int(data["height"][index])
            line_key = tuple(str(data[key][index]) for key in ("page_num", "block_num", "par_num", "line_num"))
        except (IndexError, TypeError, ValueError) as exc:
            raise OCRProcessingError("Tesseract returned invalid word metadata.") from exc
        if width < 0 or height < 0:
            continue

        group = groups.setdefault(line_key, {"words": [], "confidences": [], "boxes": []})
        group["words"].append(word)
        if 0 <= confidence_percent <= 100:
            group["confidences"].append(confidence_percent / 100.0)
        group["boxes"].append((left, top, left + width, top + height))

    lines: list[OCRLine] = []
    for group in groups.values():
        boxes = group["boxes"]
        confidence_values = group["confidences"]
        bounding_box = None
        if boxes:
            left = min(box[0] for box in boxes)
            top = min(box[1] for box in boxes)
            right = max(box[2] for box in boxes)
            bottom = max(box[3] for box in boxes)
            bounding_box = [(float(left), float(top)), (float(right), float(top)),
                            (float(right), float(bottom)), (float(left), float(bottom))]
        confidence = sum(confidence_values) / len(confidence_values) if confidence_values else None
        lines.append(OCRLine(
            text=" ".join(group["words"]),
            confidence=confidence,
            bounding_box=bounding_box,
        ))
    return lines
