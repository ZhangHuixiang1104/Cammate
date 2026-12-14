"""SQLite snapshots and atomic publication; embedding inference happens elsewhere."""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import sqlite3

from .embeddings import RagUnavailable

SCHEMA_VERSION = "2"


@dataclass
class IndexSnapshot:
    metadata: dict
    chunks: list[dict]
    documents: list[dict]

    @property
    def revision(self):
        return self.metadata.get("generation") or self.metadata.get("fingerprint")


def _exists(conn, table):
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        is not None
    )


def _metadata(conn):
    return (
        dict(conn.execute("SELECT name,value FROM rag_metadata"))
        if _exists(conn, "rag_metadata")
        else {}
    )


def read_index(path: Path) -> IndexSnapshot:
    if not path.is_file():
        return IndexSnapshot({}, [], [])
    try:
        with closing(
            sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
        ) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            metadata = _metadata(conn)
            chunks = (
                [
                    dict(row)
                    for row in conn.execute(
                        "SELECT * FROM rag_chunks ORDER BY chunk_id"
                    )
                ]
                if _exists(conn, "rag_chunks")
                else []
            )
            documents = (
                [
                    dict(row)
                    for row in conn.execute(
                        "SELECT * FROM rag_documents ORDER BY document_id"
                    )
                ]
                if _exists(conn, "rag_documents")
                else []
            )
        return IndexSnapshot(metadata, chunks, documents)
    except sqlite3.Error as error:
        raise RagUnavailable("knowledge index cannot be read") from error


def _ensure_schema(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS rag_metadata(name TEXT PRIMARY KEY,value TEXT NOT NULL)"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS rag_documents(
        document_id TEXT PRIMARY KEY,title TEXT NOT NULL,source_path TEXT NOT NULL,content_hash TEXT NOT NULL)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS rag_chunks(
        chunk_id TEXT PRIMARY KEY,source_id TEXT NOT NULL,title TEXT NOT NULL,
        body TEXT NOT NULL,vector BLOB NOT NULL)"""
    )
    columns = {row[1] for row in conn.execute("PRAGMA table_info(rag_chunks)")}
    additions = {
        "document_id": "TEXT NOT NULL DEFAULT ''",
        "source_path": "TEXT NOT NULL DEFAULT ''",
        "position": "INTEGER NOT NULL DEFAULT 0",
        "embedding_key": "TEXT NOT NULL DEFAULT ''",
    }
    for name, definition in additions.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE rag_chunks ADD COLUMN {name} {definition}")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_rag_chunk_document ON rag_chunks(document_id)"
    )


def publish(
    path: Path,
    previous: IndexSnapshot,
    documents: list[dict],
    chunks: list[dict],
    metadata: dict,
) -> None:
    """Reject a builder whose read generation was replaced while it encoded."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=15)) as conn, conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("BEGIN IMMEDIATE")
        current = _metadata(conn)
        revision = current.get("generation") or current.get("fingerprint")
        if revision != previous.revision:
            raise RagUnavailable(
                "knowledge index changed during build; retry the build"
            )
        _ensure_schema(conn)
        new_chunks = {row["chunk_id"]: row for row in chunks}
        old_chunks = {row["chunk_id"]: row for row in previous.chunks}
        conn.executemany(
            "DELETE FROM rag_chunks WHERE chunk_id=?",
            [(key,) for key in old_chunks.keys() - new_chunks.keys()],
        )
        columns = (
            "chunk_id",
            "source_id",
            "title",
            "body",
            "vector",
            "document_id",
            "source_path",
            "position",
            "embedding_key",
        )
        changed = [row for key, row in new_chunks.items() if old_chunks.get(key) != row]
        conn.executemany(
            """INSERT INTO rag_chunks(chunk_id,source_id,title,body,vector,document_id,source_path,position,embedding_key)
            VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(chunk_id) DO UPDATE SET
            source_id=excluded.source_id,title=excluded.title,body=excluded.body,vector=excluded.vector,
            document_id=excluded.document_id,source_path=excluded.source_path,
            position=excluded.position,embedding_key=excluded.embedding_key""",
            [tuple(row[name] for name in columns) for row in changed],
        )
        new_docs = {row["document_id"]: row for row in documents}
        old_docs = {row["document_id"]: row for row in previous.documents}
        conn.executemany(
            "DELETE FROM rag_documents WHERE document_id=?",
            [(key,) for key in old_docs.keys() - new_docs.keys()],
        )
        conn.executemany(
            """INSERT INTO rag_documents(document_id,title,source_path,content_hash) VALUES(?,?,?,?)
            ON CONFLICT(document_id) DO UPDATE SET title=excluded.title,source_path=excluded.source_path,content_hash=excluded.content_hash""",
            [
                (
                    row["document_id"],
                    row["title"],
                    row["source_path"],
                    row["content_hash"],
                )
                for key, row in new_docs.items()
                if old_docs.get(key) != row
            ],
        )
        conn.executemany(
            "INSERT OR REPLACE INTO rag_metadata(name,value) VALUES(?,?)",
            metadata.items(),
        )
