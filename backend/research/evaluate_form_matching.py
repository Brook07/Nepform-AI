"""Evaluate deterministic and local semantic matching on synthetic labels only."""

from __future__ import annotations

import argparse
from importlib.metadata import version
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.schemas.forms import DetectedField  # noqa: E402
from app.services.form_matching import match_fields  # noqa: E402
from app.services.semantic_matcher import get_semantic_model  # noqa: E402


def metrics(rows: list[dict[str, Any]], semantic: bool) -> dict[str, Any]:
    dummy_profile = {
        key: {"status": "found", "user_verified": True, "normalized_value": "SYNTHETIC"}
        for key in (
            "full_name_ne", "full_name_en", "date_of_birth_bs", "date_of_birth_ad",
            "citizenship_number", "gender", "father_name", "mother_name",
            "permanent_address", "district", "municipality", "ward_number",
            "issuing_authority", "issue_date_bs", "issue_date_ad",
        )
    }
    model = get_semantic_model() if semantic else None
    correct_total = true_positive = predicted = gold = 0
    unmatched_correct = unmatched_total = false_unmatched = 0
    by_group: dict[str, list[tuple[str | None, str | None]]] = {}
    for index, row in enumerate(rows):
        field = DetectedField(field_id=f"synthetic-{index}", control_type="input", label=row["label"])
        result = match_fields([field], dummy_profile, model)[0]
        prediction = result.suggested_profile_field
        expected = row["expected"]
        correct_total += prediction == expected
        true_positive += prediction is not None and prediction == expected
        predicted += prediction is not None
        gold += expected is not None
        if expected is None:
            unmatched_total += 1
            unmatched_correct += prediction is None
            false_unmatched += prediction is not None
        by_group.setdefault(row["group"], []).append((prediction, expected))

    precision = true_positive / predicted if predicted else 0.0
    recall = true_positive / gold if gold else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0

    def group_metrics(items: list[tuple[str | None, str | None]]) -> dict[str, float | int]:
        count = len(items)
        return {
            "count": count,
            "accuracy": sum(prediction == expected for prediction, expected in items) / count if count else 0,
            "unmatched_correct": sum(prediction is None and expected is None for prediction, expected in items),
        }

    return {
        "accuracy": correct_total / len(rows) if rows else 0.0,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "unmatched_field_recall": unmatched_correct / unmatched_total if unmatched_total else 0.0,
        "unmatched_false_positive_count": false_unmatched,
        "groups": {key: group_metrics(items) for key, items in sorted(by_group.items())},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=BACKEND_DIR / "research/fixtures/form_labels_synthetic.json")
    parser.add_argument("--output", type=Path, default=BACKEND_DIR / "research/evaluation/form_matching_metrics.json")
    args = parser.parse_args()
    rows = json.loads(args.dataset.read_text(encoding="utf-8"))
    report = {
        "dataset_id": "synthetic_bilingual_form_labels_v1",
        "sample_count": len(rows),
        "synthetic_only": True,
        "threshold": 0.72,
        "ambiguity_margin": 0.08,
        "dictionary_only": metrics(rows, semantic=False),
        "dictionary_plus_semantic": metrics(rows, semantic=True),
        "semantic_model": get_semantic_model().model_name,
        "sentence_transformers_version": version("sentence-transformers"),
        "timestamp_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "labels_or_profile_values_persisted": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
