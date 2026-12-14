"""后台线程生命周期、入队、执行、心跳包装与恢复。"""

from __future__ import annotations

import asyncio
import logging
import os
import queue
import time
import uuid
from threading import Lock, Thread
from typing import Any

from fastapi import HTTPException
from providers.image_errors import ImageGenerationError

from app.core.config import SETTINGS
from app.core.database import open_db
from app.models.schemas import (CommunityCocreateComposeRequest, CommunityComposeRequest,
                                CommunityCocreateComposeResponse, CommunityComposeResponse)

from . import generation_recovery

from .common import (
    _int_or_none,
    _safe_int,
)
from .composition import (
    _cocreate_core,
    _compose_core,
)
from .job_policy import (
    _CREATIVE_DEFAULT_PRIORITY,
    _CREATIVE_HEARTBEAT_SEC,
    _CREATIVE_JOB_HARD_TIMEOUT_SEC,
    _CREATIVE_RECOVERY_INTERVAL_SEC,
    _CREATIVE_RETRY_MAX,
    _CREATIVE_STALE_HEARTBEAT_SEC,
    _compute_retry_delay_sec,
    _CreativeJobCanceledError,
    _CreativeJobLeaseLostError,
    _job_ready_score,
)
from .job_results import (
    _mark_job_success,
)
from .job_store import (
    _claim_next_creative_job,
    _clear_job_lease,
    _finalize_running_job_canceled,
    _mark_job_failed,
    _raise_if_job_cancel_requested,
    _record_job_event,
    _touch_job_heartbeat,
    _touch_worker_heartbeat,
)
from .resources import (
    _OBJECT_STORAGE,
    _REDIS_QUEUE,
)

logger = logging.getLogger("app.community")


_JOB_LOCK = Lock()


_JOB_QUEUE: queue.Queue[int] = queue.Queue()


_JOB_WORKERS_STARTED = False


_JOB_WORKER_THREADS: list[Thread] = []


def bootstrap_creative_runtime() -> None:
    """Initialize creative runtime; start embedded workers for local/demo runs."""
    if _should_start_embedded_worker():
        _ensure_job_worker_started()


def _should_start_embedded_worker() -> bool:
    if SETTINGS.creative_embedded_worker:
        return True
    if SETTINGS.creative_queue_backend != "redis":
        return False
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    return app_env not in {"prod", "production"}


def _enqueue_creative_job(job_id: int, delay_sec: float = 0) -> bool:
    safe_job_id = max(0, int(job_id))
    safe_delay = max(0.0, float(delay_sec))
    try:
        if SETTINGS.creative_queue_backend == "redis":
            score = _job_ready_score_for_job(safe_job_id)
            if safe_delay:
                _REDIS_QUEUE.enqueue_delayed(
                    safe_job_id, score, int(time.time() + safe_delay)
                )
            else:
                _REDIS_QUEUE.enqueue_ready(safe_job_id, score)
        elif safe_delay:

            def delayed_enqueue() -> None:
                time.sleep(safe_delay)
                _enqueue_creative_job(safe_job_id)

            Thread(
                target=delayed_enqueue,
                name=f"community-job-delay-{safe_job_id}",
                daemon=True,
            ).start()
        else:
            _ensure_job_worker_started()
            _JOB_QUEUE.put(safe_job_id)
        return True
    except Exception:
        now = int(time.time())
        conn = open_db()
        try:
            conn.execute(
                """UPDATE community_creative_jobs
                   SET status = 'failed', progress = 100, next_retry_at = NULL,
                       error_code = 'queue_unavailable', error_message = '任务队列暂不可用，请稍后重试',
                       lease_expires_at = NULL, updated_at = ?, finished_at = ?
                   WHERE id = ? AND status = 'queued'""",
                (now, now, safe_job_id),
            )
            conn.commit()
        finally:
            conn.close()
        logger.exception("community.creative.enqueue_failed job_id=%d", safe_job_id)
        return False


def _ensure_job_worker_started() -> None:
    global _JOB_WORKERS_STARTED
    with _JOB_LOCK:
        if _JOB_WORKERS_STARTED:
            return
        worker_count = max(1, int(SETTINGS.community_creative_worker_count))
        for index in range(worker_count):
            worker = Thread(
                target=_job_worker_loop,
                args=(index + 1,),
                name=f"community-creative-worker-{index + 1}",
                daemon=True,
            )
            worker.start()
            _JOB_WORKER_THREADS.append(worker)
        _JOB_WORKERS_STARTED = True
        _recover_stale_running_jobs()
        if SETTINGS.creative_queue_backend != "redis":
            for _ in range(max(1, worker_count)):
                _JOB_QUEUE.put(0)
        logger.info("community.creative.worker.started worker_count=%d", worker_count)


def _job_worker_loop(worker_index: int) -> None:
    last_recover_at = 0
    worker_name = f"community-creative-worker-{worker_index}"
    while True:
        token: int | None = None
        try:
            _touch_worker_heartbeat(worker_name)
            if SETTINGS.creative_queue_backend == "redis":
                token = _REDIS_QUEUE.pop_ready(
                    timeout_sec=SETTINGS.creative_worker_poll_sec
                )
            else:
                try:
                    token = _JOB_QUEUE.get(timeout=1.0)
                except queue.Empty:
                    token = None

            now = int(time.time())
            if (
                worker_index == 1
                and now - last_recover_at >= _CREATIVE_RECOVERY_INTERVAL_SEC
            ):
                _recover_stale_running_jobs()
                last_recover_at = now

            _process_creative_job(
                trigger_job_id=(token if token and token > 0 else None),
                worker_name=worker_name,
            )
        except Exception as exc:
            logger.exception(
                "community.creative.worker.error worker=%d job_id=%s reason=%r",
                worker_index,
                token,
                exc,
            )
        finally:
            _touch_worker_heartbeat(worker_name)
            if token is not None and SETTINGS.creative_queue_backend != "redis":
                _JOB_QUEUE.task_done()


def _process_creative_job(
    trigger_job_id: int | None = None, worker_name: str = "worker"
) -> None:
    claimed = _claim_next_creative_job(
        trigger_job_id=trigger_job_id, worker_name=worker_name
    )
    if claimed is None:
        return
    job_id, job_type, payload, attempt_token = claimed

    try:
        request_id = f"creative_{uuid.uuid4().hex[:14]}"
        _raise_if_job_cancel_requested(job_id, attempt_token=attempt_token)
        restored = generation_recovery.restore(job_id, attempt_token)
        if job_type == "compose":
            req = CommunityComposeRequest.model_validate(payload)
            result = _run_async_with_heartbeat(
                job_id,
                _generated_result(job_id, attempt_token, req, restored, cocreate=False),
                attempt_token=attempt_token,
            )
            _raise_if_job_cancel_requested(job_id, attempt_token=attempt_token)
            _mark_job_success(
                job_id=job_id,
                attempt_token=attempt_token,
                request_id=request_id,
                provider=result.provider,
                model=result.model,
                implementation_status=result.implementation_status,
                composed_image_base64=result.composed_image_base64,
                compare_input_base64=result.compare_input_base64,
                placeholder_notes=result.placeholder_notes,
            )
        elif job_type == "cocreate":
            req = CommunityCocreateComposeRequest.model_validate(payload)
            result = _run_async_with_heartbeat(
                job_id,
                _generated_result(job_id, attempt_token, req, restored, cocreate=True),
                attempt_token=attempt_token,
            )
            _raise_if_job_cancel_requested(job_id, attempt_token=attempt_token)
            _mark_job_success(
                job_id=job_id,
                attempt_token=attempt_token,
                request_id=request_id,
                provider=result.provider,
                model=result.model,
                implementation_status=result.implementation_status,
                composed_image_base64=result.composed_image_base64,
                compare_input_base64=result.compare_input_base64,
                placeholder_notes=result.placeholder_notes,
            )
        else:
            _handle_job_failure(
                job_id=job_id,
                attempt_token=attempt_token,
                error_message=f"unsupported job type: {job_type}",
                retryable=False,
                error_code="unsupported_job_type",
            )
    except _CreativeJobLeaseLostError:
        return
    except ImageGenerationError as exc:
        _handle_job_failure(
            job_id=job_id,
            attempt_token=attempt_token,
            error_message=str(exc),
            retryable=exc.retryable,
            error_code=exc.code,
        )
    except _CreativeJobCanceledError as exc:
        _finalize_running_job_canceled(
            job_id=job_id,
            attempt_token=attempt_token,
            reason=str(exc) or "cancelled by user",
        )
    except TimeoutError as exc:
        _handle_job_failure(
            job_id=job_id,
            attempt_token=attempt_token,
            error_message=str(exc)[:240] or "creative job timeout",
            retryable=True,
            error_code="provider_timeout",
        )
    except HTTPException as exc:
        _handle_job_failure(
            job_id=job_id,
            attempt_token=attempt_token,
            error_message=str(exc.detail),
            retryable=False,
            error_code="request_invalid",
        )
    except Exception as exc:
        _handle_job_failure(
            job_id=job_id,
            attempt_token=attempt_token,
            error_message=str(exc)[:240] or "creative job failed",
            retryable=True,
            error_code=_classify_job_error(exc),
        )


async def _generated_result(job_id, token, req, restored, *, cocreate):
    response_type = CommunityCocreateComposeResponse if cocreate else CommunityComposeResponse
    if restored is not None:
        return response_type.model_validate(restored)
    operation = _cocreate_core if cocreate else _compose_core
    result = await operation(req, job_id=job_id, attempt_token=token)
    await asyncio.to_thread(generation_recovery.checkpoint, job_id, token, result.model_dump())
    return result


def _run_async_with_heartbeat(
    job_id: int, coro: Any, *, attempt_token: str = ""
) -> Any:
    async def run() -> Any:
        task = asyncio.create_task(coro)
        deadline = asyncio.get_running_loop().time() + _CREATIVE_JOB_HARD_TIMEOUT_SEC
        try:
            while not task.done():
                _raise_if_job_cancel_requested(job_id, attempt_token=attempt_token)
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    raise TimeoutError("creative job timed out")
                if not _touch_job_heartbeat(job_id, attempt_token=attempt_token):
                    raise _CreativeJobLeaseLostError(
                        "job heartbeat no longer owns this attempt"
                    )
                await asyncio.wait(
                    {task}, timeout=min(_CREATIVE_HEARTBEAT_SEC, remaining)
                )
            _raise_if_job_cancel_requested(job_id, attempt_token=attempt_token)
            if asyncio.get_running_loop().time() >= deadline:
                raise TimeoutError("creative job timed out")
            return task.result()
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return asyncio.run(run())


def _handle_job_failure(
    job_id: int,
    error_message: str,
    retryable: bool,
    error_code: str = "job_failed",
    *,
    attempt_token: str = "",
) -> None:
    try:
        retryable, error_code = generation_recovery.failure_policy(job_id, attempt_token, retryable, error_code)
    except _CreativeJobLeaseLostError:
        return
    if error_code == "image_outcome_unknown":
        error_message = "云端可能已收到生成请求，结果待核查；已暂停重复提交"
    safe_error = (error_message or "creative job failed")[:280]
    safe_code = (error_code or "job_failed")[:64]
    now = int(time.time())

    conn = open_db()
    try:
        row = conn.execute(
            """
            SELECT status, retry_count, max_retries, cancel_requested, cancel_reason, attempt_token, lease_expires_at
            FROM community_creative_jobs
            WHERE id = ?
            """,
            (job_id,),
        ).fetchone()
        if row is None:
            return

        status = str(row["status"] or "")
        if status != "running" or row["attempt_token"] != attempt_token:
            return
        if attempt_token and (row["lease_expires_at"] or 0) <= now:
            return

        if _safe_int(row["cancel_requested"], default=0) == 1:
            conn.commit()
            _finalize_running_job_canceled(
                job_id=job_id,
                attempt_token=attempt_token,
                reason=str(row["cancel_reason"] or "cancelled by user"),
            )
            return

        retry_count = max(0, _safe_int(row["retry_count"], default=0))
        max_retries = max(0, _safe_int(row["max_retries"], default=_CREATIVE_RETRY_MAX))
        if retryable and retry_count < max_retries:
            delay_sec = _compute_retry_delay_sec(retry_count)
            next_retry_at = now + delay_sec
            cur = conn.execute(
                """
                UPDATE community_creative_jobs
                SET status = 'queued',
                    progress = 0,
                    retry_count = ?,
                    next_retry_at = ?,
                    error_message = ?,
                    error_code = ?,
                    started_at = NULL,
                    heartbeat_at = NULL,
                    lease_expires_at = NULL,
                    cancel_reason = '',
                    updated_at = ?,
                    finished_at = NULL
                WHERE id = ? AND status = 'running' AND cancel_requested = 0 AND attempt_token = ?
                """,
                (
                    retry_count + 1,
                    next_retry_at,
                    safe_error,
                    safe_code,
                    now,
                    job_id,
                    attempt_token,
                ),
            )
            conn.commit()
            if cur.rowcount > 0:
                _record_job_event(
                    job_id=job_id,
                    event_type="retry_scheduled",
                    message=safe_error[:160],
                    payload={
                        "error_code": safe_code,
                        "next_retry_at": next_retry_at,
                        "retry_count": retry_count + 1,
                        "delay_sec": delay_sec,
                    },
                )
                _enqueue_creative_job(job_id, delay_sec)
            return
    finally:
        conn.close()

    _mark_job_failed(
        job_id=job_id,
        error_message=safe_error,
        error_code=safe_code,
        attempt_token=attempt_token,
    )


def _recover_stale_running_jobs() -> None:
    now = int(time.time())
    stale_heartbeat_before = now - _CREATIVE_STALE_HEARTBEAT_SEC
    conn = open_db()
    try:
        rows = conn.execute(
            """
            SELECT id, retry_count, max_retries, cancel_requested, cancel_reason, heartbeat_at, lease_expires_at, attempt_token
            FROM community_creative_jobs
            WHERE status = 'running'
              AND (
                    (lease_expires_at IS NOT NULL AND lease_expires_at <= ?)
                 OR (lease_expires_at IS NULL AND heartbeat_at IS NOT NULL AND heartbeat_at <= ?)
              )
            ORDER BY COALESCE(lease_expires_at, heartbeat_at) ASC, id ASC
            LIMIT 120
            """,
            (now, stale_heartbeat_before),
        ).fetchall()
        if not rows:
            return

        for row in rows:
            job_id = int(row["id"])
            attempt_token = str(row["attempt_token"])
            stale_reason = "lease_expired"
            if _int_or_none(row["lease_expires_at"]) is None:
                stale_reason = "heartbeat_stale"
            if _safe_int(row["cancel_requested"], default=0) == 1:
                _finalize_running_job_canceled(
                    job_id=job_id,
                    attempt_token=attempt_token,
                    reason=str(row["cancel_reason"] or "cancelled by user"),
                )
                continue

            retry_count = max(0, _safe_int(row["retry_count"], default=0))
            max_retries = max(
                0, _safe_int(row["max_retries"], default=_CREATIVE_RETRY_MAX)
            )
            if retry_count < max_retries:
                delay_sec = _compute_retry_delay_sec(retry_count)
                next_retry_at = now + delay_sec
                cur = conn.execute(
                    """
                    UPDATE community_creative_jobs
                    SET status = 'queued',
                        progress = 0,
                        retry_count = ?,
                        next_retry_at = ?,
                        error_message = ?,
                        error_code = ?,
                        started_at = NULL,
                        heartbeat_at = NULL,
                        lease_expires_at = NULL,
                        cancel_reason = '',
                        updated_at = ?,
                        finished_at = NULL
                    WHERE id = ? AND status = 'running' AND attempt_token = ?
                    AND ((lease_expires_at IS NOT NULL AND lease_expires_at <= ?)
                         OR (lease_expires_at IS NULL AND heartbeat_at <= ?))
                    """,
                    (
                        retry_count + 1,
                        next_retry_at,
                        f"worker {stale_reason.replace('_', ' ')}, auto retry scheduled",
                        stale_reason,
                        now,
                        job_id,
                        attempt_token,
                        now,
                        stale_heartbeat_before,
                    ),
                )
                conn.commit()
                if cur.rowcount > 0:
                    _record_job_event(
                        job_id=job_id,
                        event_type="recovered",
                        message=f"worker {stale_reason.replace('_', ' ')}, auto retry scheduled",
                        payload={
                            "error_code": stale_reason,
                            "next_retry_at": next_retry_at,
                        },
                    )
                    _enqueue_creative_job(job_id, delay_sec)
                continue

            cur = conn.execute(
                """
                UPDATE community_creative_jobs
                SET status = 'failed',
                    progress = 100,
                    error_message = ?,
                    error_code = ?,
                    heartbeat_at = ?,
                    lease_expires_at = NULL,
                    updated_at = ?,
                    finished_at = ?
                WHERE id = ? AND status = 'running' AND attempt_token = ?
                    AND ((lease_expires_at IS NOT NULL AND lease_expires_at <= ?)
                         OR (lease_expires_at IS NULL AND heartbeat_at <= ?))
                """,
                (
                    f"worker {stale_reason.replace('_', ' ')}",
                    stale_reason,
                    now,
                    now,
                    now,
                    job_id,
                    attempt_token,
                    now,
                    stale_heartbeat_before,
                ),
            )
            conn.commit()
            if cur.rowcount == 0:
                continue
            _clear_job_lease(job_id, attempt_token=attempt_token)
            _record_job_event(
                job_id=job_id,
                event_type="failed",
                message=f"worker {stale_reason.replace('_', ' ')}",
                payload={"error_code": stale_reason},
            )
    finally:
        conn.close()


def _classify_job_error(exc: Exception) -> str:
    message = str(exc).strip().lower()
    if "timeout" in message:
        return "provider_timeout"
    if "permission" in message or "forbidden" in message:
        return "permission_denied"
    if "decode" in message or "image" in message:
        return "image_processing_failed"
    if "network" in message or "connection" in message or "connect" in message:
        return "network_error"
    return "job_failed"


def run_creative_worker_forever() -> None:
    _ensure_job_worker_started()
    logger.info(
        "community.creative.worker.process backend=%s redis_url=%s storage_provider=%s embedded=%s",
        SETTINGS.creative_queue_backend,
        SETTINGS.creative_redis_url,
        SETTINGS.creative_storage_provider,
        SETTINGS.creative_embedded_worker,
    )
    while True:
        alive = sum(1 for thread in _JOB_WORKER_THREADS if thread.is_alive())
        if alive <= 0:
            raise RuntimeError("creative workers are not alive")
        time.sleep(10)


def worker_startup_self_check() -> tuple[bool, list[str]]:
    issues: list[str] = []
    conn = None
    try:
        conn = open_db()
        conn.execute("SELECT 1").fetchone()
    except Exception as exc:
        issues.append(f"db_unavailable:{exc}")
    finally:
        if conn is not None:
            conn.close()

    if SETTINGS.creative_queue_backend == "redis" and not _REDIS_QUEUE.ping():
        issues.append("redis_unavailable")

    try:
        _OBJECT_STORAGE.preflight()
    except Exception as exc:
        issues.append(f"storage_unavailable:{exc}")

    return len(issues) == 0, issues


def _job_ready_score_for_job(job_id: int) -> float:
    conn = open_db()
    try:
        row = conn.execute(
            "SELECT priority, created_at FROM community_creative_jobs WHERE id = ?",
            (job_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return float(int(time.time()))
    return _job_ready_score(
        priority=_safe_int(row["priority"], default=_CREATIVE_DEFAULT_PRIORITY),
        created_at=_safe_int(row["created_at"], default=int(time.time())),
        job_id=job_id,
    )
