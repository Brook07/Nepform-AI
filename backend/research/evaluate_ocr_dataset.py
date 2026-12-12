"""Run actual PaddleOCR inference over the synthetic image-quality variants."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
RESEARCH_DIR = BACKEND_DIR / "research"
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(RESEARCH_DIR))

import cv2  # noqa: E402
import paddle  # noqa: E402

from app.services.image_processing import decode_and_preprocess  # noqa: E402
from app.services.ocr import extract_text  # noqa: E402
from evaluate_ocr import score  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=RESEARCH_DIR / "fixtures/ocr_dataset_synthetic.json")
    parser.add_argument("--ground-truth", type=Path, help="Optional shared transcription for older manifests.")
    parser.add_argument("--output", type=Path, default=RESEARCH_DIR / "evaluation/ocr_dataset_metrics.json")
    args = parser.parse_args()
    manifest = json.loads(args.dataset.read_text(encoding="utf-8"))
    rows = []
    for sample in manifest:
        image_path = (RESEARCH_DIR / "fixtures" / sample["image"]).resolve()
        if not image_path.is_relative_to((RESEARCH_DIR / "fixtures").resolve()):
            raise ValueError("Manifest image path escapes the synthetic fixture directory")
        reference_path = args.ground_truth or (RESEARCH_DIR / "fixtures" / sample.get("ground_truth", "synthetic_citizenship_ground_truth.txt"))
        reference_path = reference_path.resolve()
        if not reference_path.is_relative_to((RESEARCH_DIR / "fixtures").resolve()):
            raise ValueError("Manifest transcription path escapes the synthetic fixture directory")
        reference = reference_path.read_text(encoding="utf-8").strip()
        encoded = image_path.read_bytes()
        processed = decode_and_preprocess(encoded, "image/png")
        prediction = "\n".join(extract_text(processed))
        metrics = score(reference, prediction, mode="opencv_preprocessed")
        rows.append({"sample_id": sample["sample_id"], "source_id": sample.get("source_id", sample["sample_id"]), "quality": sample["quality"], **metrics})
        print(f"Completed PaddleOCR inference: {sample['sample_id']}")

    reference_characters = sum(row["reference_characters"] for row in rows)
    reference_words = sum(row["reference_words"] for row in rows)
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row["quality"], []).append(row)
    group_summary = {
        quality: {
            "count": len(items),
            "mean_cer": sum(item["cer"] for item in items) / len(items),
            "mean_wer": sum(item["wer"] for item in items) / len(items),
        }
        for quality, items in grouped.items()
    }
    report = {
        "dataset_id": "synthetic_citizenship_image_quality_v1",
        "synthetic_source_count": len({row["source_id"] for row in rows}),
        "derived_image_count": sum(row["sample_id"].endswith("_clean") is False for row in rows),
        "sample_count": len(rows),
        "engine": "PaddleOCR",
        "paddlepaddle_version": paddle.__version__,
        "opencv_version": cv2.__version__,
        "recognition_language": "ne",
        "recognition_model": "devanagari_PP-OCRv3_mobile_rec",
        "preprocessing": "existing OpenCV upload preprocessing pipeline",
        "mean_cer": sum(row["cer"] for row in rows) / len(rows),
        "mean_wer": sum(row["wer"] for row in rows) / len(rows),
        "micro_cer": sum(row["character_edits"] for row in rows) / max(reference_characters, 1),
        "micro_wer": sum(row["word_edits"] for row in rows) / max(reference_words, 1),
        "by_quality": group_summary,
        "samples": rows,
        "transcriptions_or_predictions_persisted": False,
        "timestamp_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
