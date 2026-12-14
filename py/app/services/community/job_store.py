"""任务领取、进度、心跳、终态与事件持久化。"""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any

from app.core.config import SETTINGS
from app.core.database import open_db

from .common import (
    _int_or_none,
    _safe_int,
)
from .job_policy import (
    _CREATIVE_DEFAULT_PRIORITY,
    _CREATIVE_JOB_LEASE_SEC,
    _CreativeJobCanceledError,
    _CreativeJobLeaseLostError,
)
from .resources import (
    _REDIS_QUEUE,
)

logger = logging.getLogger("app.community")


def _claim_next_creative_job(
    trigger_job_id: int | None = None,
    worker_name: str = "worker",
) -> tuple[int, str, dict[str, Any], str] | None:
    if trigger_job_id is not None and trigger_job_id > 0:
        claimed = _claim_specific_creative_job(
            job_id=trigger_job_id, worker_name=worker_name
        )
        if claimed is not None:
            return claimed
    now = int(time.time())
    conn = open_db()
    try:
        for _ in range(3):
            row = conn.execute(
                """
                SELECT id, job_type, request_payload
                FROM community_creative_jobs
                WHERE status = 'queued'
                  AND cancel_requested = 0
                  AND (next_retry_at IS NULL OR next_retry_at <= ?)
                ORDER BY priority DESC, created_at ASC, id ASC
                LIMIT 1
                """,
                (now,),
            ).fetchone()
            if row is None:
                return None

            job_id = int(row["id"])
            attempt_token = uuid.uuid4().hex
            cur = conn.execute(
                """
                UPDATE community_creative_jobs
                SET status = 'running', attempt_token = ?,
                    progress = 12,
                    next_retry_at = NULL,
                    started_at = COALESCE(started_at, ?),
                    heartbeat_at = ?,
                    lease_expires_at = ?,
                    cancel_reason = '',
                    updated_at = ?
                WHERE id = ? AND status = 'queued' AND cancel_requested = 0
                """,
                (
                    attempt_token,
                    now,
                    now,
                    now + _CREATIVE_JOB_LEASE_SEC,
                    now,
                    job_id,
                ),
            )
            conn.commit()
            if cur.rowcount <= 0:
                continue

            payload_text = str(row["request_payload"] or "{}")
            payload = json.loads(payload_text) if payload_text.strip() else {}
            safe_job_type = str(row["job_type"] or "").strip().lower()
            if SETTINGS.creative_queue_backend == "redis":
                _REDIS_QUEUE.set_lease(job_id, _CREATIVE_JOB_LEASE_SEC, attempt_token)
            _record_job_event(
                job_id=job_id,
                event_type="running",
                message=f"{safe_job_type} job claimed by worker",
                payload={
                    "priority": _CREATIVE_DEFAULT_PRIORITY,
                    "worker_name": worker_name,
                },
            )
            return (
                job_id,
                safe_job_type,
                payload if isinstance(payload, dict) else {},
                attempt_token,
            )
        return None
    finally:
        conn.close()


def _claim_specific_creative_job(
    job_id: int, worker_name: str
) -> tuple[int, str, dict[str, Any], str] | None:
    now = int(time.time())
    conn = open_db()
    try:
        row = conn.execute(
            """
            SELECT id, job_type, request_payload, next_retry_at
            FROM community_creative_jobs
            WHERE id = ? AND status = 'queued' AND cancel_requested = 0
            """,
            (job_id,),
        ).fetchone()
        if row is None:
            return None
        next_retry_at = _int_or_none(row["next_retry_at"])
        if next_retry_at is not None and next_retry_at > now:
            return None
        attempt_token = uuid.uuid4().hex
        cur = conn.execute(
            """
            UPDATE community_creative_jobs
            SET status = 'running', attempt_token = ?,
                progress = 12,
                next_retry_at = NULL,
                started_at = COALESCE(started_at, ?),
                heartbeat_at = ?,
                lease_expires_at = ?,
                cancel_reason = '',
                updated_at = ?
            WHERE id = ? AND status = 'queued' AND cancel_requested = 0
            """,
            (attempt_token, now, now, now + _CREATIVE_JOB_LEASE_SEC, now, job_id),
        )
        conn.commit()
        if cur.rowcount <= 0:
            return None
        payload_text = str(row["request_payload"] or "{}")
        payload = json.loads(payload_text) if payload_text.strip() else {}
        safe_job_type = str(row["job_type"] or "").strip().lower()
        if SETTINGS.creative_queue_backend == "redis":
            _REDIS_QUEUE.set_lease(job_id, _CREATIVE_JOB_LEASE_SEC, attempt_token)
        _record_job_event(
            job_id=job_id,
            event_type="running",
            message=f"{safe_job_type} job claimed by worker",
            payload={"worker_name": worker_name},
        )
        return (
            job_id,
            safe_job_type,
            payload if isinstance(payload, dict) else {},
            attempt_token,
        )
    finally:
        conn.close()


def _mark_job_failed(
    job_id: int,
    error_message: str,
    error_code: str = "job_failed",
    *,
    attempt_token: str = "",
) -> bool:
    now = int(time.time())
    conn = open_db()
    try:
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
            """,
            (
                (error_message or "creative job failed")[:280],
                (error_code or "job_failed")[:64],
                now,
                now,
                now,
                job_id,
                attempt_token,
            ),
        )
        conn.commit()
        if cur.rowcount > 0:
            _clear_job_lease(job_id, attempt_token=attempt_token)
            _record_job_event(
                job_id=job_id,
                event_type="failed",
                message=(error_message or "creative job failed")[:160],
                payload={"error_code": (error_code or "job_failed")[:64]},
            )
        return cur.rowcount > 0
    finally:
        conn.close()


def _finalize_running_job_canceled(
    job_id: int, reason: str = "cancelled by user", *, attempt_token: str = ""
) -> bool:
    now = int(time.time())
    safe_reason = (reason or "cancelled by user")[:280]
    conn = open_db()
    try:
        cur = conn.execute(
            """
            UPDATE community_creative_jobs
            SET status = 'canceled',
                progress = 100,
                request_payload = '{}',
                cancel_requested = 1,
                cancel_reason = ?,
                next_retry_at = NULL,
                heartbeat_at = ?,
                lease_expires_at = NULL,
                error_message = ?,
                error_code = 'user_canceled',
                updated_at = ?,
                finished_at = ?
            WHERE id = ? AND status = 'running' AND attempt_token = ?
            """,
            (safe_reason, now, safe_reason, now, now, job_id, attempt_token),
        )
        conn.commit()
        if cur.rowcount > 0:
            _clear_job_lease(job_id, attempt_token=attempt_token)
            _record_job_event(
                job_id=job_id,
                event_type="canceled",
                message=safe_reason,
                payload={"error_code": "user_canceled"},
            )
        return cur.rowcount > 0
    finally:
        conn.close()


def _touch_job_heartbeat(job_id: int, *, attempt_token: str = "") -> bool:
    now = int(time.time())
    conn = open_db()
    try:
        cur = conn.execute(
            """
            UPDATE community_creative_jobs
            SET heartbeat_at = ?,
                lease_expires_at = ?,
                updated_at = ?
            WHERE id = ? AND status = 'running' AND attempt_token = ? AND (attempt_token = '' OR lease_expires_at > ?)
            """,
            (now, now + _CREATIVE_JOB_LEASE_SEC, now, job_id, attempt_token, now),
        )
        conn.commit()
        if cur.rowcount > 0 and SETTINGS.creative_queue_backend == "redis":
            _REDIS_QUEUE.set_lease(job_id, _CREATIVE_JOB_LEASE_SEC, attempt_token)
        return cur.rowcount > 0
    finally:
        conn.close()


def _update_job_progress(
    job_id: int | None, progress: int, *, attempt_token: str = ""
) -> bool:
    if job_id is None:
        return False
    safe_progress = max(0, min(99, int(progress)))
    now = int(time.time())
    conn = open_db()
    try:
        cur = conn.execute(
            """
            UPDATE community_creative_jobs
            SET progress = CASE WHEN progress < ? THEN ? ELSE progress END,
                heartbeat_at = ?,
                lease_expires_at = ?,
                updated_at = ?
            WHERE id = ? AND status = 'running' AND attempt_token = ? AND (attempt_token = '' OR lease_expires_at > ?)
            """,
            (
                safe_progress,
                safe_progress,
                now,
                now + _CREATIVE_JOB_LEASE_SEC,
                now,
                job_id,
                attempt_token,
                now,
            ),
        )
        conn.commit()
        if cur.rowcount > 0 and SETTINGS.creative_queue_backend == "redis":
            _REDIS_QUEUE.set_lease(job_id, _CREATIVE_JOB_LEASE_SEC, attempt_token)
        return cur.rowcount > 0
    finally:
        conn.close()


def _touch_worker_heartbeat(worker_name: str) -> None:
    if SETTINGS.creative_queue_backend != "redis":
        return
    try:
        _REDIS_QUEUE.touch_worker(
            worker_name, SETTINGS.creative_worker_heartbeat_ttl_sec
        )
    except Exception:
        return


def _raise_if_job_cancel_requested(job_id: int, *, attempt_token: str = "") -> None:
    conn = open_db()
    try:
        row = conn.execute(
            """
            SELECT cancel_requested, cancel_reason, status, attempt_token, lease_expires_at
            FROM community_creative_jobs
            WHERE id = ?
            """,
            (job_id,),
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        raise _CreativeJobCanceledError("job disappeared")
    if row["attempt_token"] != attempt_token or row["status"] != "running":
        raise _CreativeJobLeaseLostError("job execution attempt was replaced")
    if attempt_token and (row["lease_expires_at"] or 0) <= int(time.time()):
        raise _CreativeJobLeaseLostError("job execution lease expired")
    if _safe_int(row["cancel_requested"], default=0) == 1:
        raise _CreativeJobCanceledError(
            str(row["cancel_reason"] or "cancelled by user")
        )


def _record_job_event(
    job_id: int, event_type: str, message: str, payload: dict[str, Any]
) -> None:
    now = int(time.time())
    safe_type = (event_type or "info").strip().lower()[:48] or "info"
    safe_message = (message or "").strip()[:280]
    conn = open_db()
    try:
        conn.execute(
            """
            INSERT INTO community_creative_job_events(job_id, event_type, message, payload, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                job_id,
                safe_type,
                safe_message,
                json.dumps(payload, ensure_ascii=False),
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _clear_job_lease(job_id: int, *, attempt_token: str = "") -> None:
    if SETTINGS.creative_queue_backend == "redis":
        try:
            _REDIS_QUEUE.clear_lease(job_id, attempt_token=attempt_token)
        except Exception:
            logger.warning("community.creative.clear_lease_failed job_id=%d", job_id)


def _record_creative_job(
    user_id: int,
    job_type: str,
    reference_post_id: int,
    implementation_status: str,
    request_payload: dict[str, Any],
    result_meta: dict[str, Any],
) -> None:
    now = int(time.time())
    provider = str(result_meta.get("provider") or "")
    model = str(result_meta.get("model") or "")
    safe_status = (
        implementation_status
        if implementation_status in {"ready", "placeholder"}
        else "ready"
    )
    conn = open_db()
    try:
        cur = conn.execute(
            """
            INSERT INTO community_creative_jobs(
                user_id, job_type, reference_post_id, status, progress,
                implementation_status, request_payload, result_meta,
                provider, model, created_at, updated_at, finished_at
            ) VALUES (?, ?, ?, 'success', 100, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                job_type,
                reference_post_id,
                safe_status,
                json.dumps(request_payload, ensure_ascii=False),
                json.dumps(result_meta, ensure_ascii=False),
                provider,
                model,
                now,
                now,
                now,
            ),
        )
        job_id = int(cur.lastrowid)
        conn.commit()
    finally:
        conn.close()
    _record_job_event(
        job_id=job_id,
        event_type="recorded",
        message=f"{job_type} result recorded",
        payload={"implementation_status": safe_status},
    )
