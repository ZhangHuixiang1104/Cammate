"""Multi-document, incremental-publication and MCP regressions; no paid API."""

import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from app.services.photo_agent.knowledge import search
from app.services.photo_agent.knowledge_corpus import chunks, load_corpus
from app.services.photo_agent.mcp_client import McpToolClient
from app.services.photo_agent.rag import RagUnavailable, VectorKnowledgeBase


class CountingEncoder:
    def __init__(self):
        self.batches = []
        self.on_documents = None
        self.on_query = None

    def documents(self, texts):
        self.batches.append(list(texts))
        if self.on_documents:
            hook, self.on_documents = self.on_documents, None
            hook()
        return np.array([self.vector(text) for text in texts], dtype=np.float32)

    def query(self, text):
        if self.on_query:
            hook, self.on_query = self.on_query, None
            hook()
        return np.array(self.vector(text), dtype=np.float32)

    @staticmethod
    def vector(text):
        return (
            [1, 0, 0]
            if "人像" in text
            else ([0, 1, 0] if "夜景" in text else [0, 0, 1])
        )


class KnowledgeUpgradeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.corpus = self.root / "corpus"
        self.corpus.mkdir()
        self.guide = self.corpus / "guide.md"
        self.original = (
            "# 指南\n\n## 人像补光\n侧光改善面部阴影。\n\n## 夜景稳定\n使用支撑物。\n"
        )
        self.guide.write_text(self.original, encoding="utf-8")
        self.manifest = self.corpus / "manifest.json"
        self.entries = [
            {
                "id": "guide",
                "path": "guide.md",
                "sections": {
                    "人像补光": "portrait-light",
                    "夜景稳定": "night-stability",
                },
            }
        ]
        self.save_manifest()
        self.encoder = CountingEncoder()
        self.kb = self.instance(self.encoder)

    def save_manifest(self):
        self.manifest.write_text(
            json.dumps({"version": 1, "documents": self.entries}, ensure_ascii=False),
            encoding="utf-8",
        )

    def instance(self, encoder=None, model="counting-v1"):
        return VectorKnowledgeBase(
            self.manifest,
            self.root / "index.sqlite",
            encoder=encoder or CountingEncoder(),
            model=model,
        )

    def add_document(self):
        (self.corpus / "workflow.md").write_text(
            "# 工作流\n\n## 结果核查\n结果不确定时停止重复提交。", encoding="utf-8"
        )
        self.entries.append(
            {
                "id": "workflow",
                "path": "workflow.md",
                "sections": {"结果核查": "workflow-check"},
            }
        )
        self.save_manifest()

    def database_rows(self):
        with closing(sqlite3.connect(self.kb.index)) as conn:
            return conn.execute(
                "SELECT chunk_id,source_id,body,vector FROM rag_chunks ORDER BY chunk_id"
            ).fetchall()

    def test_multiple_documents_share_lexical_and_vector_provenance(self):
        self.add_document()
        status = self.kb.build()
        self.assertEqual(status["documents"], 2)
        self.assertEqual(status["chunks"], 3)
        hit = self.kb.search("人像")["items"][0]
        self.assertEqual(hit["source_id"], "portrait-light")
        self.assertEqual(hit["document_id"], "guide")
        self.assertEqual(hit["source_path"], "guide.md")
        with patch.dict(
            os.environ,
            {
                "PHOTO_AGENT_RAG_BACKEND": "lexical",
                "PHOTO_AGENT_KNOWLEDGE_PATH": str(self.manifest),
            },
        ):
            lexical = search("人像")["items"][0]
        self.assertEqual(lexical["source_id"], hit["source_id"])
        self.assertEqual(lexical["document_id"], hit["document_id"])

    def test_noop_build_does_not_call_encoder_or_change_generation(self):
        first = self.kb.build()
        self.encoder.batches.clear()
        second = self.kb.build()
        self.assertFalse(second["changed"])
        self.assertEqual(second["generation"], first["generation"])
        self.assertEqual(second["build"]["encoded_chunks"], 0)
        self.assertEqual(second["build"]["reused_chunks"], 2)
        self.assertEqual(self.encoder.batches, [])

    def test_editing_one_section_reuses_the_other_vector(self):
        self.kb.build()
        before = {row[1]: row[3] for row in self.database_rows()}
        self.guide.write_text(
            self.original.replace("侧光改善面部阴影。", "人像可以使用反光板。"),
            encoding="utf-8",
        )
        result = self.kb.build()
        self.assertEqual(result["build"]["encoded_chunks"], 1)
        self.assertEqual(result["build"]["reused_chunks"], 1)
        self.assertEqual(result["build"]["removed_chunks"], 1)
        after = {row[1]: row[3] for row in self.database_rows()}
        self.assertEqual(before["night-stability"], after["night-stability"])

    def test_new_document_encodes_only_new_content(self):
        self.kb.build()
        self.add_document()
        result = self.kb.build()
        self.assertEqual(result["build"]["encoded_chunks"], 1)
        self.assertEqual(result["build"]["reused_chunks"], 2)

    def test_deleted_document_removes_chunks_without_reencoding_survivors(self):
        self.add_document()
        self.kb.build()
        self.entries.pop()
        self.save_manifest()
        result = self.kb.build()
        self.assertEqual(result["documents"], 1)
        self.assertEqual(result["build"]["encoded_chunks"], 0)
        self.assertEqual(result["build"]["removed_chunks"], 1)
        self.assertNotIn("workflow-check", {row[1] for row in self.database_rows()})

    def test_reordering_and_inserting_headings_keep_existing_ids(self):
        before = {part.source_id: part.chunk_id for part in chunks(self.manifest)}
        self.guide.write_text(
            "# 指南\n\n## 新增\n新的资料。\n\n## 夜景稳定\n使用支撑物。\n\n## 人像补光\n侧光改善面部阴影。\n",
            encoding="utf-8",
        )
        after = {part.source_id: part.chunk_id for part in chunks(self.manifest)}
        for source_id, chunk_id in before.items():
            self.assertEqual(after[source_id], chunk_id)

    def test_reordering_sections_reuses_all_embeddings(self):
        self.kb.build()
        self.guide.write_text(
            "# 指南\n\n## 夜景稳定\n使用支撑物。\n\n## 人像补光\n侧光改善面部阴影。\n",
            encoding="utf-8",
        )
        result = self.kb.build()
        self.assertEqual(result["build"]["encoded_chunks"], 0)
        self.assertEqual(result["build"]["reused_chunks"], 2)

    def test_manifest_ids_survive_document_and_heading_rename(self):
        before = chunks(self.manifest)[0].source_id
        renamed = self.corpus / "renamed.md"
        self.guide.rename(renamed)
        renamed.write_text(
            self.original.replace("人像补光", "人像光线"), encoding="utf-8"
        )
        self.entries[0]["path"] = "renamed.md"
        self.entries[0]["sections"] = {
            "人像光线": "portrait-light",
            "夜景稳定": "night-stability",
        }
        self.save_manifest()
        self.assertIn(before, {part.source_id for part in chunks(self.manifest)})
        self.assertIn(
            "portrait-light", {part.source_id for part in chunks(self.manifest)}
        )

    def test_single_markdown_and_manifest_directory_are_supported(self):
        self.assertEqual(len(chunks(self.guide)), 2)
        self.assertEqual(chunks(self.corpus), chunks(self.manifest))
        parts = chunks(self.guide)
        self.guide.write_text(
            "# 指南\n\n## 新增\n新的内容。\n" + self.original.split("\n\n", 1)[1],
            encoding="utf-8",
        )
        self.assertTrue(
            {part.source_id for part in parts}
            <= {part.source_id for part in chunks(self.guide)}
        )

    def test_fenced_headings_are_not_registered_as_sections(self):
        self.guide.write_text(
            "# 指南\n\n## 人像补光\n正文\n```markdown\n## 示例标题\n```\n后续正文",
            encoding="utf-8",
        )
        parts = chunks(self.manifest)
        self.assertEqual(len(parts), 1)
        self.assertIn("## 示例标题", parts[0].text)

    def test_repeated_identical_chunks_have_distinct_ids_and_deduplicated_embeddings(
        self,
    ):
        self.guide.write_text("# 指南\n\n## 人像补光\n" + "a" * 1000, encoding="utf-8")
        parts = chunks(self.manifest)
        self.assertEqual(len(parts), len({part.chunk_id for part in parts}))
        self.assertEqual(parts[0].text[-60:], parts[1].text[:60])
        info = self.kb.build()
        self.assertLess(
            info["build"]["embedding_inputs"], info["build"]["encoded_chunks"]
        )

    def test_duplicate_document_and_source_ids_are_rejected(self):
        self.add_document()
        self.entries[1]["id"] = "guide"
        self.save_manifest()
        with self.assertRaises(ValueError):
            load_corpus(self.manifest)
        self.entries[1]["id"] = "workflow"
        self.entries[1]["sections"] = {"结果核查": "portrait-light"}
        self.save_manifest()
        with self.assertRaises(ValueError):
            load_corpus(self.manifest)

    def test_manifest_cannot_read_paths_outside_its_directory(self):
        (self.root / "private.md").write_text("# 私有资料", encoding="utf-8")
        self.entries[0]["path"] = "../private.md"
        self.save_manifest()
        with self.assertRaisesRegex(ValueError, "escapes"):
            load_corpus(self.manifest)

    def test_empty_manifest_and_empty_document_are_rejected(self):
        self.entries = []
        self.save_manifest()
        with self.assertRaises(ValueError):
            load_corpus(self.manifest)
        self.guide.write_text("", encoding="utf-8")
        with self.assertRaises(ValueError):
            chunks(self.guide)

    def test_missing_source_keeps_previous_index(self):
        before = self.kb.build()
        self.guide.unlink()
        with self.assertRaises(OSError):
            self.kb.build()
        with closing(sqlite3.connect(self.kb.index)) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT value FROM rag_metadata WHERE name='generation'"
                ).fetchone()[0],
                before["generation"],
            )

    def test_force_and_model_change_reencode_all_chunks(self):
        self.kb.build()
        self.assertEqual(self.kb.build(force=True)["build"]["encoded_chunks"], 2)
        other = self.instance(model="counting-v2")
        self.assertFalse(other.status()["ready"])
        self.assertEqual(other.build()["build"]["encoded_chunks"], 2)

    def test_legacy_index_is_migrated_only_after_successful_encoding(self):
        with closing(sqlite3.connect(self.kb.index)) as conn, conn:
            conn.execute(
                "CREATE TABLE rag_metadata(name TEXT PRIMARY KEY,value TEXT NOT NULL)"
            )
            conn.execute("INSERT INTO rag_metadata VALUES('fingerprint','legacy')")
            conn.execute(
                "CREATE TABLE rag_chunks(chunk_id TEXT PRIMARY KEY,source_id TEXT,title TEXT,body TEXT,vector BLOB)"
            )
            conn.execute(
                "INSERT INTO rag_chunks VALUES('old','old','旧资料','正文',?)",
                (np.array([1, 0, 0], dtype="<f4").tobytes(),),
            )
        self.assertEqual(self.kb.status()["reason"], "index_legacy")
        self.encoder.on_documents = lambda: (_ for _ in ()).throw(
            RuntimeError("encoder failed")
        )
        with self.assertRaises(RuntimeError):
            self.kb.build()
        with closing(sqlite3.connect(self.kb.index)) as conn:
            self.assertEqual(
                conn.execute("SELECT chunk_id FROM rag_chunks").fetchone()[0], "old"
            )
            self.assertNotIn(
                "embedding_key",
                {row[1] for row in conn.execute("PRAGMA table_info(rag_chunks)")},
            )
        info = self.kb.build()
        self.assertTrue(info["ready"])
        self.assertEqual(info["schema_version"], "2")
        self.assertEqual(info["build"]["encoded_chunks"], 2)

    def test_failed_encoding_preserves_previous_generation(self):
        before = self.kb.build()
        rows = self.database_rows()
        self.encoder.on_documents = lambda: (_ for _ in ()).throw(
            RuntimeError("encoder failed")
        )
        with self.assertRaises(RuntimeError):
            self.kb.build(force=True)
        self.assertEqual(self.database_rows(), rows)
        self.assertEqual(self.kb.status()["generation"], before["generation"])

    def test_source_change_during_encoding_is_not_published(self):
        before = self.kb.build()
        self.encoder.on_documents = lambda: self.guide.write_text(
            self.original + "发生变化", encoding="utf-8"
        )
        with self.assertRaisesRegex(RagUnavailable, "sources changed"):
            self.kb.build(force=True)
        self.assertEqual(self.kb.status()["generation"], before["generation"])
        self.assertFalse(self.kb.status()["ready"])

    def test_concurrent_builder_cannot_overwrite_newer_publication(self):
        self.kb.build()
        published = []
        self.encoder.on_documents = lambda: published.append(
            self.instance().build(force=True)["generation"]
        )
        with self.assertRaisesRegex(RagUnavailable, "index changed"):
            self.kb.build(force=True)
        self.assertEqual(self.kb.status()["generation"], published[0])
        self.assertTrue(self.kb.status()["ready"])

    def test_sql_failure_rolls_back_chunks_documents_and_metadata(self):
        before = self.kb.build()
        rows = self.database_rows()
        with closing(sqlite3.connect(self.kb.index)) as conn, conn:
            conn.execute(
                "CREATE TRIGGER reject_new BEFORE INSERT ON rag_chunks WHEN NEW.title='新增' BEGIN SELECT RAISE(ABORT,'test failure'); END"
            )
        self.guide.write_text(self.original + "\n## 新增\n新的资料。", encoding="utf-8")
        with self.assertRaises(sqlite3.IntegrityError):
            self.kb.build()
        self.assertEqual(self.database_rows(), rows)
        self.assertEqual(self.kb.status()["generation"], before["generation"])

    def test_query_uses_one_index_generation_during_publication(self):
        first = self.kb.build()
        self.encoder.on_query = lambda: self.instance().build(force=True)
        result = self.kb.search("人像")
        self.assertEqual(result["generation"], first["generation"])
        self.assertNotEqual(result["generation"], self.kb.status()["generation"])
        self.assertEqual(result["items"][0]["source_id"], "portrait-light")

    def test_source_change_during_query_rejects_stale_answer(self):
        self.kb.build()
        self.encoder.on_query = lambda: self.guide.write_text(
            self.original + "发生变化", encoding="utf-8"
        )
        with self.assertRaisesRegex(RagUnavailable, "sources changed"):
            self.kb.search("人像")

    def test_corrupt_vector_is_rejected_and_incrementally_repaired(self):
        self.kb.build()
        with closing(sqlite3.connect(self.kb.index)) as conn, conn:
            conn.execute(
                "UPDATE rag_chunks SET vector=? WHERE source_id='portrait-light'",
                (b"bad",),
            )
        with self.assertRaisesRegex(RagUnavailable, "corrupt"):
            self.kb.search("人像")
        result = self.kb.build()
        self.assertEqual(result["build"]["encoded_chunks"], 1)
        self.assertEqual(result["build"]["reused_chunks"], 1)
        self.assertTrue(self.kb.search("人像")["items"])

    def test_corrupt_dimension_metadata_is_rebuilt(self):
        self.kb.build()
        with closing(sqlite3.connect(self.kb.index)) as conn, conn:
            conn.execute(
                "UPDATE rag_metadata SET value='invalid' WHERE name='dimension'"
            )
        self.assertFalse(self.kb.status()["ready"])
        with self.assertRaisesRegex(RagUnavailable, "dimension"):
            self.kb.search("人像")
        result = self.kb.build()
        self.assertTrue(result["ready"])
        self.assertEqual(result["build"]["encoded_chunks"], 2)

    def test_missing_generation_cannot_be_reported_ready(self):
        self.kb.build()
        with closing(sqlite3.connect(self.kb.index)) as conn, conn:
            conn.execute("DELETE FROM rag_metadata WHERE name='generation'")
        self.assertFalse(self.kb.status()["ready"])
        with self.assertRaises(RagUnavailable):
            self.kb.search("人像")
        result = self.kb.build()
        self.assertTrue(result["ready"])
        self.assertTrue(result["changed"])
        self.assertEqual(result["build"]["encoded_chunks"], 0)

    def test_invalid_queries_and_thresholds_are_rejected(self):
        self.kb.build()
        for query, limit in (("", 3), ("x" * 201, 3), ("人像", 0), ("人像", True)):
            with self.assertRaises(ValueError):
                self.kb.search(query, limit)
        with self.assertRaises(ValueError):
            self.kb.search("人像", minimum_score=float("nan"))

    def test_low_similarity_does_not_fill_top_k_with_irrelevant_sources(self):
        self.kb.build()
        self.assertEqual(self.kb.search("完全无关")["items"], [])

    def test_real_mcp_child_receives_the_custom_knowledge_manifest(self):
        async def check():
            client = McpToolClient(self.root / "catalog.sqlite")
            try:
                result = await client.call(
                    "search_photography_knowledge", {"query": "人像补光", "limit": 2}
                )
                self.assertEqual(result["transport"], "mcp_stdio")
                self.assertEqual(result["items"][0]["source_id"], "portrait-light")
                self.assertEqual(result["items"][0]["document_id"], "guide")
            finally:
                await client.aclose()

        with patch.dict(
            os.environ,
            {
                "PHOTO_AGENT_RAG_BACKEND": "lexical",
                "PHOTO_AGENT_KNOWLEDGE_PATH": str(self.manifest),
            },
        ):
            asyncio.run(check())


if __name__ == "__main__":
    unittest.main()
