from pathlib import Path
import tempfile
import unittest
import numpy as np

from app.services.photo_agent.rag import VectorKnowledgeBase, RagUnavailable, chunks


class TinyEncoder:
    def documents(self, texts):
        return np.array(
            [[1, 0, 0] if "人像" in text else [0, 1, 0] for text in texts],
            dtype=np.float32,
        )

    def query(self, text):
        return np.array([1, 0, 0] if "人像" in text else [0, 1, 0], dtype=np.float32)


class VectorRagTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.corpus = self.root / "guide.md"
        self.corpus.write_text(
            "# 知识\n\n## 人像补光\n侧光改善面部阴影。\n\n## 夜景稳定\n三脚架减少拖影。",
            encoding="utf-8",
        )
        self.kb = VectorKnowledgeBase(
            self.corpus,
            self.root / "vectors.sqlite",
            encoder=TinyEncoder(),
            model="test-encoder",
        )

    def test_atomic_persisted_vectors_rank_and_keep_sources(self):
        info = self.kb.build()
        self.assertTrue(info["ready"])
        self.assertEqual(info["dimension"], 3)
        result = self.kb.search("人像暗部")
        self.assertEqual(result["retrieval"], "local_vector_cosine")
        self.assertTrue(result["items"][0]["source_id"].startswith("src-"))
        self.assertEqual(result["items"][0]["title"], "人像补光")
        self.assertEqual(result["items"][0]["score"], 1)
        reopened = VectorKnowledgeBase(
            self.corpus, self.kb.index, encoder=TinyEncoder(), model="test-encoder"
        )
        self.assertEqual(reopened.search("夜间模糊")["items"][0]["title"], "夜景稳定")

    def test_missing_or_stale_index_is_not_a_lexical_fallback(self):
        with self.assertRaises(RagUnavailable):
            self.kb.search("人像")
        self.kb.build()
        self.corpus.write_text(
            self.corpus.read_text(encoding="utf-8") + "新增知识", encoding="utf-8"
        )
        self.assertFalse(self.kb.status()["ready"])
        with self.assertRaises(RagUnavailable):
            self.kb.search("人像")

    def test_failed_rebuild_preserves_previous_generation(self):
        self.kb.build()

        class Broken(TinyEncoder):
            def documents(self, texts):
                raise RuntimeError("inference failed")

        self.kb._encoder = Broken()
        with self.assertRaises(RuntimeError):
            self.kb.build(force=True)
        self.assertTrue(self.kb.status()["ready"])

    def test_model_mismatch_and_invalid_query_are_rejected(self):
        self.kb.build()
        other = VectorKnowledgeBase(
            self.corpus, self.kb.index, encoder=TinyEncoder(), model="another-model"
        )
        with self.assertRaises(RagUnavailable):
            other.search("人像")
        with self.assertRaises(ValueError):
            self.kb.search("", 0)

    def test_overlapping_chunks_have_unique_provenance(self):
        self.corpus.write_text("# Corpus\n\n## 人像\n" + "a" * 1000, encoding="utf-8")
        parts = chunks(self.corpus)
        self.assertGreater(len(parts), 1)
        self.assertEqual(len({c.chunk_id for c in parts}), len(parts))
        self.assertEqual(parts[0].text[-60:], parts[1].text[:60])


if __name__ == "__main__":
    unittest.main()
