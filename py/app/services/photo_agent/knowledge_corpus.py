"""Read explicitly listed Markdown sources and keep provenance independent of order."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re

CHUNK_SIZE = 450
CHUNK_OVERLAP = 60
CHUNK_STRATEGY = "markdown-h2-content-v2-450-60"
MAX_CHUNKS = 2000
MAX_DOCUMENTS = 128
MAX_SOURCE_BYTES = 2 * 1024 * 1024
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}\Z")


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _identifier(value, description: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError(
            f"invalid {description}: use 1..80 ASCII identifier characters"
        )
    return value


def configured_corpus_path() -> Path:
    return Path(
        os.getenv(
            "PHOTO_AGENT_KNOWLEDGE_PATH",
            str(Path(__file__).with_name("knowledge_manifest.json")),
        )
    )


@dataclass(frozen=True)
class Document:
    document_id: str
    title: str
    source_path: str
    content_hash: str


@dataclass(frozen=True)
class Section:
    document_id: str
    document_title: str
    source_path: str
    source_id: str
    title: str
    text: str


@dataclass(frozen=True)
class Chunk:
    source_id: str
    chunk_id: str
    title: str
    text: str
    document_id: str = ""
    document_title: str = ""
    source_path: str = ""
    position: int = 0

    @property
    def embedding_text(self) -> str:
        return self.title + "\n" + self.text


@dataclass(frozen=True)
class CorpusSnapshot:
    documents: tuple[Document, ...]
    sections: tuple[Section, ...]
    fingerprint: str


def _read(path: Path) -> str:
    if path.suffix.lower() != ".md":
        raise ValueError("knowledge documents must be Markdown files")
    if path.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError("knowledge document exceeds the 2 MiB limit")
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ValueError("knowledge document is empty")
    return text


def _sections(text: str, fallback_title: str) -> list[tuple[str, str]]:
    """Ignore headings inside code fences; retain H2 paragraphs as one source."""
    result, body = [], []
    title = None
    fence = None
    for line in text.splitlines():
        marker = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
        if marker:
            run = marker.group(1)
            if fence is None:
                fence = run
            elif run[0] == fence[0] and len(run) >= len(fence):
                fence = None
            if title is not None:
                body.append(line)
            continue
        heading = re.match(r"^##[ \t]+(.+?)\s*#*\s*$", line) if fence is None else None
        if heading:
            if title is not None and "\n".join(body).strip():
                result.append((title, "\n".join(body).strip()))
            title, body = heading.group(1).strip(), []
        elif title is not None:
            body.append(line)
    if title is not None and "\n".join(body).strip():
        result.append((title, "\n".join(body).strip()))
    if title is None:
        result = [(fallback_title, text.strip())]
    if not result:
        raise ValueError("knowledge document contains no nonempty sections")
    titles = [item[0] for item in result]
    if len(set(titles)) != len(titles):
        raise ValueError(
            "duplicate section titles need separate documents or distinct headings"
        )
    return result


def load_corpus(path: Path) -> CorpusSnapshot:
    path = Path(path).resolve()
    if path.is_dir():
        path = path / "manifest.json"
    root = path.parent
    if path.suffix.lower() == ".md":
        entries = [{"id": "doc-" + _digest(path.name)[:16], "path": path.name}]
    else:
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(manifest, dict) or manifest.get("version") != 1:
            raise ValueError("knowledge manifest must declare version 1")
        entries = manifest.get("documents")
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_DOCUMENTS:
        raise ValueError("knowledge manifest must contain 1..128 documents")

    documents, sections, identities = [], [], []
    doc_ids, source_ids, paths = set(), set(), set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("invalid knowledge document declaration")
        document_id = _identifier(entry.get("id"), "document id")
        relative = entry.get("path")
        if (
            not isinstance(relative, str)
            or not relative
            or Path(relative).is_absolute()
        ):
            raise ValueError("knowledge paths must be relative to the manifest")
        source = (root / relative).resolve()
        if not source.is_relative_to(root):
            raise ValueError("knowledge document escapes the manifest directory")
        if document_id in doc_ids or source in paths:
            raise ValueError("duplicate document id or document path")
        doc_ids.add(document_id)
        paths.add(source)
        text = _read(source)
        first_title = re.search(r"(?m)^#[ \t]+(.+)$", text)
        document_title = entry.get(
            "title", first_title.group(1).strip() if first_title else source.stem
        )
        if not isinstance(document_title, str) or not 1 <= len(document_title) <= 200:
            raise ValueError("document title must contain 1..200 characters")
        aliases = entry.get("sections", {})
        if not isinstance(aliases, dict):
            raise ValueError("section aliases must map headings to stable source ids")
        for heading, source_id in aliases.items():
            if not isinstance(heading, str) or not heading.strip():
                raise ValueError("invalid section heading in manifest")
            _identifier(source_id, "source id")
        source_path = source.relative_to(root).as_posix()
        document = Document(document_id, document_title, source_path, _digest(text))
        documents.append(document)
        for title, body in _sections(text, document_title):
            source_id = aliases.get(
                title, "src-" + _digest(document_id + "\0" + title)[:24]
            )
            if source_id in source_ids:
                raise ValueError("duplicate source id across knowledge sections")
            source_ids.add(source_id)
            sections.append(
                Section(
                    document_id, document_title, source_path, source_id, title, body
                )
            )
        identities.append({**document.__dict__, "sections": aliases})

    documents.sort(key=lambda item: item.document_id)
    sections.sort(key=lambda item: (item.document_id, item.source_id))
    identities.sort(key=lambda item: item["document_id"])
    fingerprint = _digest(json.dumps(identities, ensure_ascii=False, sort_keys=True))
    return CorpusSnapshot(tuple(documents), tuple(sections), fingerprint)


def chunk_snapshot(
    snapshot: CorpusSnapshot, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP
) -> list[Chunk]:
    if not 0 <= overlap < size:
        raise ValueError("invalid chunk overlap")
    result = []
    for section in snapshot.sections:
        occurrences = {}
        for start in range(0, len(section.text), size - overlap):
            text = section.text[start : start + size]
            digest = _digest(text)[:20]
            occurrence = occurrences.get(digest, 0)
            occurrences[digest] = occurrence + 1
            suffix = f"-{occurrence}" if occurrence else ""
            result.append(
                Chunk(
                    section.source_id,
                    f"{section.source_id}:{digest}{suffix}",
                    section.title,
                    text,
                    section.document_id,
                    section.document_title,
                    section.source_path,
                    start,
                )
            )
            if start + size >= len(section.text):
                break
    if not 1 <= len(result) <= MAX_CHUNKS:
        raise ValueError("knowledge corpus must contain 1..2000 chunks")
    return result


def chunks(
    corpus: Path, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP
) -> list[Chunk]:
    return chunk_snapshot(load_corpus(corpus), size, overlap)


def validate_query(query: str, limit: int) -> None:
    if not isinstance(query, str) or not query.strip() or len(query) > 200:
        raise ValueError("knowledge query must contain 1..200 characters")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 5:
        raise ValueError("knowledge limit must be 1..5")
