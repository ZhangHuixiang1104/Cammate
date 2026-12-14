"""Trusted local MCP process and allowlisted tool bridge.

The executable/module is fixed by the application, never chosen by the model.
Only public catalog and RAG configuration is passed to the subprocess.
"""

import asyncio
from contextlib import AsyncExitStack
from datetime import timedelta
import json
import os
from pathlib import Path
import sys


class McpToolError(RuntimeError):
    pass


class McpToolClient:
    ALLOWED = {
        "search_photography_knowledge",
        "search_reference_photos",
        "search_locations",
        "get_shooting_conditions",
    }

    def __init__(self, catalog: Path):
        self.catalog = catalog
        self.stack = None
        self.session = None

    def child_environment(self):
        # Do not import config.py in the server: it would load private .env keys.
        env = {
            key: value
            for key, value in os.environ.items()
            if key.upper()
            in {
                "SYSTEMROOT",
                "WINDIR",
                "PATH",
                "PATHEXT",
                "TEMP",
                "TMP",
                "HOME",
                "USERPROFILE",
                "APPDATA",
                "LOCALAPPDATA",
                "PROGRAMDATA",
                "HF_HOME",
                "HF_ENDPOINT",
                "HTTPS_PROXY",
                "HTTP_PROXY",
                "NO_PROXY",
            }
        }
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[3])
        env["CAMMATE_MCP_CATALOG_PATH"] = str(self.catalog.resolve())
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        # Index building downloads the model explicitly. A read-only tool call
        # must use that cache, not wait for remote model-hub metadata.
        env["HF_HUB_OFFLINE"] = "1"
        env["HF_HUB_DISABLE_TELEMETRY"] = "1"
        for key in (
            "PHOTO_AGENT_RAG_BACKEND",
            "PHOTO_AGENT_KNOWLEDGE_PATH",
            "PHOTO_AGENT_RAG_INDEX_PATH",
            "PHOTO_AGENT_EMBEDDING_MODEL",
            "PHOTO_AGENT_EMBEDDING_CACHE",
        ):
            if key in os.environ:
                env[key] = os.environ[key]
        return env

    async def connect(self):
        if self.session is not None:
            return
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        stack = AsyncExitStack()
        try:
            streams = await stack.enter_async_context(
                stdio_client(
                    StdioServerParameters(
                        command=sys.executable,
                        args=["-m", "app.services.photo_agent.mcp_server"],
                        env=self.child_environment(),
                    )
                )
            )
            session = await stack.enter_async_context(
                ClientSession(
                    streams[0], streams[1], read_timeout_seconds=timedelta(seconds=20)
                )
            )
            await session.initialize()
            discovered = await session.list_tools()
            available = {tool.name for tool in discovered.tools}
            if not self.ALLOWED <= available:
                raise McpToolError("required MCP tools unavailable")
            self.stack, self.session = stack, session
        except BaseException:
            await stack.aclose()
            raise

    async def call(self, name: str, arguments: dict) -> dict:
        if name not in self.ALLOWED:
            raise ValueError("MCP tool is not allowed")
        async with asyncio.timeout(25):
            await self.connect()
            result = await self.session.call_tool(name, arguments=arguments)
        if result.isError:
            raise McpToolError("MCP tool failed")
        data = getattr(result, "structuredContent", None)
        if data is None:
            text = "".join(
                block.text
                for block in result.content
                if getattr(block, "type", None) == "text"
            )
            try:
                data = json.loads(text)
            except (TypeError, ValueError) as exc:
                raise McpToolError("invalid MCP response") from exc
        if (
            not isinstance(data, dict)
            or len(json.dumps(data, ensure_ascii=False)) > 16000
        ):
            raise McpToolError("invalid MCP result shape or size")
        return {**data, "transport": "mcp_stdio"}

    async def aclose(self):
        if self.stack is not None:
            stack = self.stack
            self.stack = self.session = None
            await stack.aclose()
