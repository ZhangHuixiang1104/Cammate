"""Start the integrated Agent API/UI. Configuration is loaded from py/.env.local."""

import argparse
import os
from pathlib import Path
import sys

PY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PY_ROOT))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Explicit offline demonstration, no real model calls",
    )
    args = parser.parse_args()
    if args.demo:
        demo_root = PY_ROOT.parent / "runs" / "agent-demo"
        os.environ.update(
            {
                "PHOTO_AGENT_DEMO": "true",
                "PHOTO_AGENT_RAG_BACKEND": "lexical",
                "PHOTO_AGENT_TOOL_TRANSPORT": "local",
                "APP_ENV": "development",
                "APP_DB_PATH": str(demo_root / "demo.db"),
                "COMMUNITY_UPLOAD_DIR": str(demo_root / "uploads"),
                "COMMUNITY_CREATIVE_RESULT_DIR": str(demo_root / "results"),
                "CREATIVE_QUEUE_BACKEND": "memory",
                "CREATIVE_EMBEDDED_WORKER": "true",
                "CREATIVE_STORAGE_PROVIDER": "local",
                "COMMUNITY_SEED_ENABLED": "true",
                "ARK_API_KEY": "",
                "ARK_IMAGE_API_KEY": "",
                "COMMUNITY_IMAGE_API_KEY": "",
                "EXTERNAL_VISION_API_KEY": "",
                "PHOTO_AGENT_API_KEY": "",
            }
        )
    from app.core.config import SETTINGS

    SETTINGS.db_path.parent.mkdir(parents=True, exist_ok=True)
    if args.demo:
        print(
            "OFFLINE DEMO: deterministic model substitute and labelled local image previews. No cloud validation."
        )
    import uvicorn

    uvicorn.run("app.agent_app:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
