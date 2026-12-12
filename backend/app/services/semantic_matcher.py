"""Replaceable multilingual semantic similarity adapter."""

from __future__ import annotations

from functools import lru_cache
from typing import Protocol

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class SimilarityModel(Protocol):
    model_name: str

    def similarities(self, query: str, candidates: list[str]) -> list[float]: ...


class SentenceTransformerSimilarity:
    """Lazy CPU-capable Sentence Transformers inference; model weights stay local."""

    model_name = MODEL_NAME

    def __init__(self) -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "Semantic matching requires the optional sentence-transformers dependency."
            ) from exc
        try:
            self._model = SentenceTransformer(MODEL_NAME)
        except Exception as exc:
            raise RuntimeError(
                "The configured semantic model could not be loaded from the local cache or model hub."
            ) from exc

    def similarities(self, query: str, candidates: list[str]) -> list[float]:
        vectors = self._model.encode([query, *candidates], normalize_embeddings=True)
        query_vector = vectors[0]
        return [float(query_vector @ vector) for vector in vectors[1:]]


@lru_cache(maxsize=1)
def get_semantic_model() -> SimilarityModel:
    return SentenceTransformerSimilarity()
