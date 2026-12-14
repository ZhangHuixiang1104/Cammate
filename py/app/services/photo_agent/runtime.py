"""Bounded async execution, backed by durable SQLite admission and fenced leases."""

import asyncio
import logging
import os
import json

from app.core.async_tasks import run_blocking
from app.models.photo_agent import AgentInput
from . import conversations, service
from .config import AgentSettings

logger = logging.getLogger("app.photo_agent.runtime")


class AgentRuntime:
    def __init__(
        self,
        settings: AgentSettings | None = None,
        *,
        model_factory=None,
        tools_factory=None,
    ):
        self.settings = settings or AgentSettings.from_env()
        self.model_factory = model_factory
        self.tools_factory = tools_factory
        if os.getenv("PHOTO_AGENT_DEMO") == "true" and model_factory is None:
            import base64
            from .demo import DemoModel, DemoTools

            self.model_factory = DemoModel
            self.tools_factory = lambda uid, req: DemoTools(
                uid, req, base64.b64decode(req.image_base64.split(",")[-1])
            )
        self.workers: list[asyncio.Task] = []

    async def start(self):
        if self.workers:
            return
        if os.getenv("PHOTO_AGENT_TOOL_TRANSPORT", "local") == "mcp":
            import importlib.util

            if importlib.util.find_spec("mcp") is None:
                raise RuntimeError("Install py/requirements.txt in the Agent Python environment")
        if os.getenv("PHOTO_AGENT_RAG_BACKEND", "lexical") == "vector":
            from .rag import configured_index

            status = await run_blocking(configured_index().status)
            if not status["ready"]:
                raise RuntimeError(
                    "Build the vector index with py/scripts/build_rag_index.py first"
                )
        await run_blocking(conversations.recover)
        self.workers = [
            asyncio.create_task(self._worker(), name=f"photo-agent-{i}")
            for i in range(self.settings.workers)
        ]

    async def stop(self):
        for worker in self.workers:
            worker.cancel()
        await asyncio.gather(*self.workers, return_exceptions=True)
        self.workers.clear()

    async def _monitor(self, row, task):
        ticks = 0
        while not task.done():
            await asyncio.sleep(0.5)
            ticks += 1
            alive = await run_blocking(conversations.active, row["id"], row["claim_token"])
            if not alive:
                task.cancel()
                return
            if ticks % 10 == 0:
                await run_blocking(
                    conversations.heartbeat,
                    row["id"],
                    row["claim_token"],
                    self.settings.lease_seconds,
                )

    async def _worker(self):
        while True:
            row = None
            try:
                await run_blocking(conversations.recover)
                row = await run_blocking(conversations.claim, self.settings)
                if row is None:
                    await asyncio.sleep(0.5)
                    continue
                request = AgentInput(
                    goal=row["goal"],
                    reference_id=row.get("reference_id"),
                    image_base64=row["image_base64"],
                    place_tag=row["place_tag"],
                    location=json.loads(row.get("location_json") or "{}") or None,
                )
                model = self.model_factory() if self.model_factory else None
                tools = self.tools_factory(row["user_id"], request) if self.tools_factory else None
                task = asyncio.create_task(
                    service.run_agent(
                        row["user_id"],
                        request,
                        claimed=row,
                        settings=self.settings,
                        model=model,
                        tools=tools,
                    )
                )
                monitor = asyncio.create_task(self._monitor(row, task))
                try:
                    await task
                except asyncio.CancelledError:
                    # Run cancellation does not terminate a worker; shutdown does.
                    if asyncio.current_task().cancelling():
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                        raise
                finally:
                    monitor.cancel()
                    await asyncio.gather(monitor, return_exceptions=True)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("agent.worker_failed kind=%s", type(exc).__name__)
                if row:
                    await run_blocking(
                        conversations.finish,
                        row["user_id"],
                        row["id"],
                        row["claim_token"],
                        status="failed",
                        message="任务执行失败，请重试",
                        steps=[],
                        history=[],
                        error_code="worker_failed",
                    )
                await asyncio.sleep(0.5)
