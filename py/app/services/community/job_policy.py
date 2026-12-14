"""创作任务时限、优先级、重试规则和取消异常。"""

from __future__ import annotations

import math
import random

from app.core.config import SETTINGS

_CREATIVE_PROVIDER_TIMEOUT_SEC = float(SETTINGS.community_creative_provider_timeout_sec)


_CREATIVE_HEARTBEAT_SEC = 2.0


_CREATIVE_JOB_LEASE_SEC = max(18, math.ceil(_CREATIVE_PROVIDER_TIMEOUT_SEC) + 8)


_CREATIVE_JOB_HARD_TIMEOUT_SEC = max(20, math.ceil(_CREATIVE_PROVIDER_TIMEOUT_SEC) + 15)


_CREATIVE_RECOVERY_INTERVAL_SEC = 10


_CREATIVE_FAILED_RECENT_WINDOW_SEC = 1800


_CREATIVE_EVENT_RECENT_WINDOW_SEC = 3600


_CREATIVE_RETRY_MAX = max(0, int(SETTINGS.community_creative_max_retries))


_CREATIVE_RETRY_BASE_SEC = max(1, int(SETTINGS.community_creative_retry_base_sec))


_CREATIVE_RETRY_MAX_DELAY_SEC = max(
    5, int(SETTINGS.community_creative_retry_max_delay_sec)
)


_CREATIVE_RETRY_JITTER_RATIO = max(
    0.0, float(SETTINGS.community_creative_retry_jitter_ratio)
)


_CREATIVE_RESULT_TTL_SEC = max(3600, int(SETTINGS.community_creative_result_ttl_sec))


_CREATIVE_STALE_HEARTBEAT_SEC = max(_CREATIVE_JOB_LEASE_SEC * 2, 30)


_CREATIVE_DEFAULT_PRIORITY = 100


class _CreativeJobLeaseLostError(RuntimeError):
    """This execution attempt no longer owns the durable job."""


class _CreativeJobCanceledError(Exception):
    pass


def _compute_retry_delay_sec(retry_count: int) -> int:
    # 指数退避 + 抖动：避免同批任务在同一秒回放导致重试风暴。
    base = max(1, _CREATIVE_RETRY_BASE_SEC)
    power = max(0, retry_count)
    exponential = min(_CREATIVE_RETRY_MAX_DELAY_SEC, base * (2**power))
    if _CREATIVE_RETRY_JITTER_RATIO <= 0:
        return max(1, int(exponential))
    jitter_span = max(1.0, float(exponential) * _CREATIVE_RETRY_JITTER_RATIO)
    lower = max(1.0, float(exponential) - jitter_span)
    upper = float(exponential) + jitter_span
    with_jitter = random.uniform(lower, upper)
    return max(1, min(_CREATIVE_RETRY_MAX_DELAY_SEC, int(round(with_jitter))))


def _job_ready_score(priority: int, created_at: int, job_id: int) -> float:
    safe_priority = max(1, min(999, int(priority)))
    safe_created = max(0, int(created_at))
    safe_job_id = max(0, int(job_id))
    return float(
        (999 - safe_priority) * 10**12 + safe_created * 10**3 + (safe_job_id % 1000)
    )


def _priority_for_job_type(job_type: str) -> int:
    normalized = (job_type or "").strip().lower()
    if normalized == "compose":
        return _CREATIVE_DEFAULT_PRIORITY
    if normalized == "cocreate":
        return _CREATIVE_DEFAULT_PRIORITY - 5
    return _CREATIVE_DEFAULT_PRIORITY
