"""Field exact-match evaluation on labelled synthetic OCR-line fixtures."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.services.extraction import extract_citizenship  # noqa: E402


def evaluate(cases: list[dict]) -> dict:
    correct: dict[str, int] = {}
    total: dict[str, int] = {}
    for case in cases:
        extraction = extract_citizenship(case["lines"], uuid4())
        actual_fields = extraction.fields.model_dump()
        for field_key, expected in case["expected"].items():
            total[field_key] = total.get(field_key, 0) + 1
            actual = actual_fields[field_key]["normalized_value"]
            correct[field_key] = correct.get(field_key, 0) + (actual == expected)
    by_field = {
        key: {"correct": correct.get(key, 0), "total": count, "exact_match_accuracy": correct.get(key, 0) / count}
        for key, count in sorted(total.items())
    }
    overall_correct = sum(correct.values())
    overall_total = sum(total.values())
    return {
        "sample_count": len(cases),
        "field_count": overall_total,
        "field_exact_match_accuracy": overall_correct / overall_total if overall_total else 0,
        "by_field": by_field,
        "ground_truth_values_persisted": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=BACKEND_DIR / "research/fixtures/extraction_cases_synthetic.json")
    parser.add_argument("--output", type=Path, default=BACKEND_DIR / "research/evaluation/extraction_metrics.json")
    args = parser.parse_args()
    result = evaluate(json.loads(args.dataset.read_text(encoding="utf-8")))
    report = {
        "dataset_id": "synthetic_citizenship_extraction_v1",
        "synthetic_only": True,
        "method": "rule-based parser over labelled synthetic OCR lines; not a full-image extraction test",
        "normalization": "Nepali digits mapped to Arabic digits; original OCR lines retained separately",
        "metrics": result,
        "timestamp_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
