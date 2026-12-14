"""Local embedding lifecycle and numeric validation shared by the vector index."""

from __future__ import annotations

from pathlib import Path
import threading
from typing import Protocol

import numpy as np

DEFAULT_MODEL = "BAAI/bge-small-zh-v1.5"
EMBEDDING_FORMAT = "passage-query-unit-float32-v1"
_MODELS = {}
_MODEL_LOCK = threading.Lock()


class RagUnavailable(RuntimeError):
    pass


class Encoder(Protocol):
    def documents(self, texts: list[str]) -> np.ndarray: ...
    def query(self, text: str) -> np.ndarray: ...


class LocalEncoder:
    def __init__(self, model: str, cache: Path):
        key = (model, str(cache.resolve()))
        with _MODEL_LOCK:
            if key not in _MODELS:
                from fastembed import TextEmbedding

                _MODELS[key] = TextEmbedding(
                    model_name=model, cache_dir=str(cache), threads=2
                )
        self.model = _MODELS[key]

    def documents(self, texts):
        return np.asarray(list(self.model.passage_embed(texts)), dtype=np.float32)

    def query(self, text):
        return np.asarray(list(self.model.query_embed(text))[0], dtype=np.float32)


def unit(values: np.ndarray) -> np.ndarray:
    values = np.asarray(values, dtype=np.float32)
    if not np.isfinite(values).all():
        raise RagUnavailable("non-finite embeddings")
    norm = np.linalg.norm(values, axis=-1, keepdims=True)
    if (norm <= 0).any():
        raise RagUnavailable("empty embedding")
    return values / norm
