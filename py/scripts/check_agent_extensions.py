"""Real local MCP/vector smoke test. No paid model or image API is called."""

import asyncio
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import SETTINGS
from app.services.photo_agent.rag import configured_index
from app.services.photo_agent.mcp_client import McpToolClient


async def check(query: str):
    status = configured_index().status()
    if not status["ready"]:
        print(
            json.dumps(
                {"vector_index": status, "instruction": "Run build_rag_index.py first"}
            )
        )
        return 2
    client = McpToolClient(SETTINGS.db_path)
    try:
        result = await client.call(
            "search_photography_knowledge", {"query": query, "limit": 3}
        )
        refs = await client.call(
            "search_reference_photos", {"scene_type": "portrait", "limit": 2}
        )
        print(
            json.dumps(
                {
                    "vector_index": status,
                    "transport": result["transport"],
                    "retrieval": result["retrieval"],
                    "sources": [
                        {"source_id": x["source_id"], "score": x["score"]}
                        for x in result["items"]
                    ],
                    "published_reference_count": len(refs["items"]),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    finally:
        await client.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", default="人像面部偏暗，如何用光线改善？")
    args = parser.parse_args()
    if not args.query.strip() or len(args.query) > 200:
        parser.error("query length must be 1..200")
    raise SystemExit(asyncio.run(check(args.query)))
