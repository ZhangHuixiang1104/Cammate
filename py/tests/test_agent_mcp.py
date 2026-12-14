import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from app.services.photo_agent.mcp_client import McpToolClient


class AgentMcpTests(unittest.TestCase):
    def test_real_stdio_initialize_discover_call_and_cleanup(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "catalog.sqlite"
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute(
                    "CREATE TABLE community_posts(id INTEGER,scene_type TEXT,place_tag TEXT,caption TEXT,rating INTEGER,created_at INTEGER,moderation_status TEXT)"
                )
                conn.execute(
                    "INSERT INTO community_posts VALUES (1,'portrait','海边','已发布参考',5,1,'published')"
                )
                conn.execute(
                    "INSERT INTO community_posts VALUES (2,'portrait','海边','私有记录',5,1,'hidden')"
                )

            async def check():
                client = McpToolClient(db)
                try:
                    knowledge = await client.call(
                        "search_photography_knowledge",
                        {"query": "人像补光", "limit": 2},
                    )
                    self.assertEqual(knowledge["transport"], "mcp_stdio")
                    self.assertTrue(knowledge["items"])
                    refs = await client.call(
                        "search_reference_photos",
                        {"scene_type": "portrait", "place_tag": "海边", "limit": 4},
                    )
                    self.assertEqual([x["post_id"] for x in refs["items"]], [1])
                    self.assertIsNotNone(client.session)
                    with self.assertRaises(ValueError):
                        await client.call("create_compose_job", {})
                finally:
                    await client.aclose()
                self.assertIsNone(client.session)

            with patch.dict(os.environ, {"PHOTO_AGENT_RAG_BACKEND": "lexical"}):
                asyncio.run(check())

    def test_model_credentials_are_not_passed_to_mcp_process(self):
        with patch.dict(
            os.environ,
            {
                "PHOTO_AGENT_API_KEY": "planning-secret",
                "ARK_API_KEY": "vision-secret",
                "COMMUNITY_IMAGE_API_KEY": "image-secret",
                "PHOTO_AGENT_RAG_BACKEND": "vector",
                "APPDATA": "C:/test-appdata",
            },
        ):
            env = McpToolClient(Path("catalog.sqlite")).child_environment()
        for key in ("PHOTO_AGENT_API_KEY", "ARK_API_KEY", "COMMUNITY_IMAGE_API_KEY"):
            self.assertNotIn(key, env)
        self.assertEqual(env["PHOTO_AGENT_RAG_BACKEND"], "vector")
        self.assertEqual(env["APPDATA"], "C:/test-appdata")
        self.assertEqual(env["HF_HUB_OFFLINE"], "1")


if __name__ == "__main__":
    unittest.main()
