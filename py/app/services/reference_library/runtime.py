"""A single durable reference worker plus periodic user-requested file cleanup."""

import asyncio, logging, time
from app.core.async_tasks import run_blocking
from . import store, planner, media

logger = logging.getLogger("app.references")


class ReferenceRuntime:
    def __init__(self):
        self.tasks = []

    async def start(self):
        if not self.tasks:
            self.tasks = [asyncio.create_task(self._worker()), asyncio.create_task(self._cleanup())]

    async def stop(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks = []

    async def _worker(self):
        while True:
            row = None
            task = None
            try:
                row = await run_blocking(store.claim)
                if row is None:
                    await asyncio.sleep(0.7)
                    continue
                task = asyncio.create_task(planner.build(row))
                deadline = time.monotonic() + 65
                while not task.done():
                    if time.monotonic() >= deadline:
                        raise TimeoutError()
                    if not await run_blocking(store.active, row["id"], row["token"]):
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                        break
                    await asyncio.wait({task}, timeout=0.7)
                if not task.cancelled():
                    analysis, plans = await task
                    await run_blocking(store.finish, row, analysis, plans)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.warning("reference.analysis_failed kind=%s", type(error).__name__)
                if row:
                    await run_blocking(store.finish, row, {}, [], "本次分析未完成，请稍后主动重试")
                await asyncio.sleep(0.5)
            finally:
                if task and not task.done():
                    task.cancel()
                if task:
                    await asyncio.gather(task, return_exceptions=True)

    async def _cleanup(self):
        from app.services.community.creation_deletion import purge_pending

        while True:
            try:
                await run_blocking(purge_pending)
                await run_blocking(media.cleanup_deleted)
            except Exception as error:
                logger.warning("reference.cleanup_failed kind=%s", type(error).__name__)
            await asyncio.sleep(5)
