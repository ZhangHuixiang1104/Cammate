"""Incrementally publish a versioned knowledge index; --force re-encodes all chunks."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import load_runtime_env

load_runtime_env()
from app.services.photo_agent.rag import configured_index


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="re-encode every chunk")
    parser.add_argument(
        "--corpus",
        type=Path,
        help="Markdown file, JSON manifest or directory containing manifest.json",
    )
    parser.add_argument("--index", type=Path, help="override SQLite index path")
    args = parser.parse_args()
    status = configured_index(corpus=args.corpus, index=args.index).build(
        force=args.force
    )
    print(json.dumps(status, ensure_ascii=False))
    raise SystemExit(0 if status["ready"] else 1)
