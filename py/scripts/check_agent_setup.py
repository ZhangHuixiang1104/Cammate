"""Read-only setup diagnostics; never prints API keys or calls a paid model."""

import argparse
import json
from pathlib import Path
import sys
import os
import importlib.util

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-redis", action="store_true")
    args = parser.parse_args()
    from app.core.config import SETTINGS
    from app.services.photo_agent.client import ToolCallClient, AgentModelError
    from app.services.photo_agent.config import AgentSettings
    from app.services.photo_agent.knowledge import CORPUS

    report = {
        "python": sys.version.split()[0],
        "knowledge_corpus": CORPUS.is_file(),
        "creative_queue_backend": SETTINGS.creative_queue_backend,
        "storage_provider": SETTINGS.creative_storage_provider,
    }
    report["mcp_installed"] = importlib.util.find_spec("mcp") is not None
    report["tool_transport"] = os.getenv("PHOTO_AGENT_TOOL_TRANSPORT", "local")
    report["rag_backend"] = os.getenv("PHOTO_AGENT_RAG_BACKEND", "lexical")
    if report["rag_backend"] == "vector":
        from app.services.photo_agent.rag import configured_index

        report["vector_index"] = configured_index().status()
    report["cloud_image_key_configured"] = bool(
        os.getenv("COMMUNITY_IMAGE_API_KEY", "").strip()
        or os.getenv("ARK_IMAGE_API_KEY", "").strip()
    )
    report["cloud_image_model_configured"] = bool(
        os.getenv("COMMUNITY_IMAGE_MODEL", "").strip()
        or os.getenv("ARK_IMAGE_MODEL", "").strip()
    )
    try:
        ToolCallClient()
        report["planning_model_configured"] = True
    except AgentModelError:
        report["planning_model_configured"] = False
    try:
        report["agent_workers"] = AgentSettings.from_env().workers
        report["agent_budgets_valid"] = True
    except (ValueError, TypeError):
        report["agent_budgets_valid"] = False
    if args.check_redis:
        from app.services.creative_queue import get_redis_creative_queue

        report["redis_reachable"] = get_redis_creative_queue().ping()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    extensions_ready = (
        report["tool_transport"] != "mcp" or report["mcp_installed"]
    ) and (
        report["rag_backend"] != "vector"
        or report.get("vector_index", {}).get("ready", False)
    )
    return (
        0
        if report["planning_model_configured"]
        and report.get("agent_budgets_valid")
        and extensions_ready
        else 2
    )


if __name__ == "__main__":
    raise SystemExit(main())
