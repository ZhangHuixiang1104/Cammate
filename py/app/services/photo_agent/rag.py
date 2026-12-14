"""Public RAG entry point; source loading, embedding and persistence are separate."""

from pathlib import Path
import os

from .embeddings import (
    DEFAULT_MODEL,
    Encoder,
    LocalEncoder,
    RagUnavailable,
    unit as _unit,
)
from .knowledge_corpus import Chunk, chunks, configured_corpus_path
from .rag_index import VectorKnowledgeBase

ROOT = Path(__file__).resolve().parents[4]


def configured_index(*, corpus: Path | None = None, index: Path | None = None):
    return VectorKnowledgeBase(
        corpus if corpus is not None else configured_corpus_path(),
        (
            index
            if index is not None
            else Path(
                os.getenv(
                    "PHOTO_AGENT_RAG_INDEX_PATH",
                    ROOT / "runs" / "rag" / "knowledge.sqlite",
                )
            )
        ),
        model=os.getenv("PHOTO_AGENT_EMBEDDING_MODEL", DEFAULT_MODEL),
        cache=Path(
            os.getenv("PHOTO_AGENT_EMBEDDING_CACHE", ROOT / "runs" / "embedding-models")
        ),
    )


__all__ = [
    "Chunk",
    "Encoder",
    "LocalEncoder",
    "RagUnavailable",
    "VectorKnowledgeBase",
    "chunks",
    "configured_index",
]
