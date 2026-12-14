"""取消调用方时等待已开始的阻塞操作收尾，避免事务在线程中悬空。"""

import asyncio
from starlette.concurrency import run_in_threadpool


async def run_blocking(function, *args, **kwargs):
    operation=asyncio.create_task(run_in_threadpool(function,*args,**kwargs))
    try:
        return await asyncio.shield(operation)
    except asyncio.CancelledError:
        while not operation.done():
            try:
                await asyncio.shield(operation)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        if not operation.cancelled():
            operation.exception()
        raise
