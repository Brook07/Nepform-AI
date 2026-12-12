"""Metric tests for synthetic extraction and matching evaluation code."""

import json
from pathlib import Path

from research.evaluate_extraction import evaluate as evaluate_extraction
from research.evaluate_form_matching import metrics as evaluate_matching


RESEARCH = Path(__file__).resolve().parents[1] / "research"


def test_synthetic_extraction_metrics_match_expected_fields():
    cases = json.loads((RESEARCH / "fixtures/extraction_cases_synthetic.json").read_text(encoding="utf-8"))
    result = evaluate_extraction(cases)
    assert result["sample_count"] == 3
    assert result["field_count"] == 27
    assert result["field_exact_match_accuracy"] == 1.0
    assert result["ground_truth_values_persisted"] is False


def test_dictionary_metrics_use_true_positive_precision_and_unmatched_recall():
    cases = json.loads((RESEARCH / "fixtures/form_labels_synthetic.json").read_text(encoding="utf-8"))
    result = evaluate_matching(cases, semantic=False)
    assert result["accuracy"] == 14 / 26
    assert result["precision"] == 1.0
    assert result["recall"] == 0.5
    assert result["unmatched_field_recall"] == 1.0
