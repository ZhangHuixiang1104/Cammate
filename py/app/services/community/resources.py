"""共享Redis队列与结果存储实例。"""

from __future__ import annotations

from app.services.creative_queue import get_redis_creative_queue
from app.services.creative_storage import get_creative_object_storage

_REDIS_QUEUE = get_redis_creative_queue()


_OBJECT_STORAGE = get_creative_object_storage()
