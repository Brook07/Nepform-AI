"""Tests for the text-free OCR metric output."""

from research.evaluate_ocr import score


def test_score_calculates_character_and_word_error_rates_without_text() -> None:
    result = score("क ख", "क ग", mode="specimen")

    assert result["cer"] == 1 / 3
    assert result["wer"] == 1 / 2
    assert result["character_edits"] == 1
    assert result["word_edits"] == 1
    assert "क ख" not in result.values()
    assert "क ग" not in result.values()
