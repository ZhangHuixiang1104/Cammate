"""单进程串行推理；同帧请求合并，其他旧帧不排队。"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import logging
import threading
import time

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="scene-inference")
_lock = threading.RLock()
_active = None
_active_key = None
_logger = logging.getLogger('app.vision.runtime')


class VisionBusy(RuntimeError):
    pass


async def detect(image: bytes, capture_mode="auto", scene_hint="", *, factory=None, max_wait=0):
    global _active, _active_key
    key = (hashlib.sha256(image).digest(), capture_mode, scene_hint, id(factory))
    deadline = time.monotonic() + max_wait
    while True:
        with _lock:
            if _active is not None and not _active.done():
                future = _active if key == _active_key else None
            else:
                def invoke():
                    if factory is None:
                        from scene_detector import get_scene_detector
                        detector = get_scene_detector()
                    else:
                        detector = factory()
                    started=time.perf_counter()
                    try:
                        return detector.detect(image, capture_mode=capture_mode, scene_hint=scene_hint)
                    finally:
                        _logger.info("vision.inference elapsed_ms=%d bytes=%d",
                                     int((time.perf_counter()-started)*1000),len(image))
                future = _executor.submit(invoke)
                _active, _active_key = future, key
                def clear(completed):
                    global _active, _active_key
                    with _lock:
                        if _active is completed:
                            _active, _active_key = None, None
                future.add_done_callback(clear)
        if future is not None:
            # 取消网络等待不取消仍在使用模型的线程。
            return await asyncio.shield(asyncio.wrap_future(future))
        if time.monotonic() >= deadline:
            raise VisionBusy("场景分析繁忙，请使用下一帧")
        await asyncio.sleep(.01)
