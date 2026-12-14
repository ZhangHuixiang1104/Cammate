"""用户侧任务创建、查询、重试、取消与运维查询。"""

from __future__ import annotations

import base64
import json
import time
from typing import Any

from fastapi import HTTPException

from app.core.config import SETTINGS
from app.core.database import open_db
from app.models.schemas import (
    CommunityCocreateComposeRequest,
    CommunityComposeRequest,
    CommunityCreativeJobView,
)

from .common import (
    _ensure_post_exists,
    _safe_int,
)
from .job_policy import (
    _CREATIVE_DEFAULT_PRIORITY,
    _CREATIVE_EVENT_RECENT_WINDOW_SEC,
    _CREATIVE_FAILED_RECENT_WINDOW_SEC,
    _CREATIVE_RESULT_TTL_SEC,
    _CREATIVE_RETRY_MAX,
    _CREATIVE_STALE_HEARTBEAT_SEC,
    _priority_for_job_type,
)
from .job_results import (
    _delete_job_artifacts,
    _row_to_creative_job_view,
)
from .job_store import (
    _record_job_event,
)
from .media import (
    _prepare_jpeg_bytes,
)
from .resources import (
    _OBJECT_STORAGE,
    _REDIS_QUEUE,
)
from .worker import (
    _JOB_WORKER_THREADS,
    _enqueue_creative_job,
    _recover_stale_running_jobs,
)


def create_compose_job(
    user_id: int, req: CommunityComposeRequest, *, agent_run_id: str | None = None
) -> CommunityCreativeJobView:
    person_bytes = _prepare_jpeg_bytes(req.person_image_base64, SETTINGS.community_upload_max_side)
    from .scene_input import scene_payload

    payload = {
        **scene_payload(req),
        "person_image_base64": base64.b64encode(person_bytes).decode("ascii"),
        "strength": req.strength,  # Kept for old API clients; not a native cloud sampling parameter.
        "require_cloud": True,
        "creative_prompt": req.creative_prompt,
    }
    return _create_creative_job(
        user_id=user_id,
        job_type="compose",
        reference_post_id=req.reference_post_id,
        payload=payload,
        agent_run_id=agent_run_id,
    )


def create_cocreate_job(
    user_id: int, req: CommunityCocreateComposeRequest
) -> CommunityCreativeJobView:
    person_a = _prepare_jpeg_bytes(req.person_a_image_base64, SETTINGS.community_upload_max_side)
    person_b = _prepare_jpeg_bytes(req.person_b_image_base64, SETTINGS.community_upload_max_side)
    from .scene_input import scene_payload

    payload = {
        **scene_payload(req),
        "person_a_image_base64": base64.b64encode(person_a).decode("ascii"),
        "person_b_image_base64": base64.b64encode(person_b).decode("ascii"),
        "creative_prompt": req.creative_prompt,
        "strength": req.strength,
    }
    return _create_creative_job(
        user_id=user_id,
        job_type="cocreate",
        reference_post_id=req.reference_post_id,
        payload=payload,
    )


def get_creative_job(user_id: int, job_id: int) -> CommunityCreativeJobView:
    conn = open_db()
    try:
        row = conn.execute(
            """
            SELECT *
            FROM community_creative_jobs
            WHERE id = ? AND user_id = ? AND NOT EXISTS(SELECT 1 FROM creative_job_deletions d WHERE d.job_id=community_creative_jobs.id)
            """,
            (job_id, user_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="creative job not found")
        return _row_to_creative_job_view(row)
    finally:
        conn.close()


def retry_creative_job(user_id: int, job_id: int) -> CommunityCreativeJobView:
    conn = open_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT *
            FROM community_creative_jobs
            WHERE id = ? AND user_id = ? AND NOT EXISTS(SELECT 1 FROM creative_job_deletions d WHERE d.job_id=community_creative_jobs.id)
            """,
            (job_id, user_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="creative job not found")
        status = str(row["status"] or "")
        job_type = str(row["job_type"] or "compose").strip().lower()
        reference_post_id = (
            int(row["reference_post_id"]) if row["reference_post_id"] is not None else None
        )
        if status != "failed":
            raise HTTPException(status_code=409, detail="only failed jobs can be retried")

        from providers.image_diagnostics import NON_RETRYABLE_INPUT_CODES

        if row["error_code"] in NON_RETRYABLE_INPUT_CODES:
            raise HTTPException(
                409, "request_needs_change: 请调整输入图片或配置后创建新任务，不能原样重试"
            )
        from .generation_recovery import require_retry_safe

        require_retry_safe(conn, job_id)
        now = int(time.time())
        if now - _safe_int(
            row["finished_at"] or row["updated_at"]
        ) >= _CREATIVE_RESULT_TTL_SEC or not json.loads(row["request_payload"] or "{}"):
            raise HTTPException(
                status_code=409,
                detail="request_image_expired: 任务图片已过期，请重新选择图片并创建任务",
            )
        if reference_post_id is not None:
            _ensure_post_exists(conn, reference_post_id)
        conn.execute(
            """
            UPDATE community_creative_jobs
            SET status = 'queued', attempt_token = '',
                progress = 0,
                priority = ?,
                retry_count = 0,
                max_retries = ?,
                next_retry_at = NULL,
                started_at = NULL,
                heartbeat_at = NULL,
                lease_expires_at = NULL,
                cancel_requested = 0,
                cancel_reason = '',
                implementation_status = 'ready',
                result_meta = '{}',
                result_image_base64 = NULL,
                result_image_path = '',
                result_storage_provider = '',
                result_storage_key = '',
                compare_input_base64 = NULL,
                compare_input_path = '',
                compare_storage_provider = '',
                compare_storage_key = '',
                mime_type = '',
                file_size = 0,
                sha256 = '',
                provider = '',
                model = '',
                error_message = '',
                error_code = '',
                request_id = '',
                placeholder_notes = '[]',
                updated_at = ?,
                finished_at = NULL
            WHERE id = ? AND status = 'failed'
            """,
            (_CREATIVE_DEFAULT_PRIORITY, _CREATIVE_RETRY_MAX, now, job_id),
        )
        conn.commit()
    finally:
        conn.close()

    _delete_job_artifacts(job_id, row=row, include_legacy_directory=False)
    _record_job_event(
        job_id=job_id,
        event_type="retry",
        message=f"{job_type} job retried by user",
        payload={"reference_post_id": reference_post_id},
    )
    _enqueue_creative_job(job_id)
    return get_creative_job(user_id=user_id, job_id=job_id)


def cancel_creative_job(user_id: int, job_id: int) -> CommunityCreativeJobView:
    conn = open_db()
    try:
        row = conn.execute(
            """
            SELECT id, status
            FROM community_creative_jobs
            WHERE id = ? AND user_id = ? AND NOT EXISTS(SELECT 1 FROM creative_job_deletions d WHERE d.job_id=community_creative_jobs.id)
            """,
            (job_id, user_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="creative job not found")

        status = str(row["status"] or "")
        if status in {"success", "failed", "canceled"}:
            raise HTTPException(status_code=409, detail="job already finished")
        if status not in {"queued", "running"}:
            raise HTTPException(status_code=409, detail="job status cannot be canceled")

        now = int(time.time())
        reason = "cancelled by user"
        if status == "queued":
            conn.execute(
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
                WHERE id = ? AND status = 'queued'
                """,
                (reason, now, reason, now, now, job_id),
            )
        else:
            conn.execute(
                """
                UPDATE community_creative_jobs
                SET cancel_requested = 1,
                    cancel_reason = ?,
                    updated_at = ?
                WHERE id = ? AND status = 'running'
                """,
                (reason, now, job_id),
            )
        conn.commit()
    finally:
        conn.close()
    _record_job_event(
        job_id=job_id,
        event_type="cancel_requested",
        message=reason,
        payload={"status": status},
    )
    return get_creative_job(user_id=user_id, job_id=job_id)


def _create_creative_job(
    user_id: int,
    job_type: str,
    reference_post_id: int | None,
    payload: dict[str, Any],
    agent_run_id: str | None = None,
) -> CommunityCreativeJobView:
    safe_job_type = (job_type or "").strip().lower()
    if safe_job_type not in {"compose", "cocreate"}:
        raise HTTPException(status_code=400, detail="unsupported creative job type")

    conn = open_db()
    try:
        if reference_post_id is not None:
            _ensure_post_exists(conn, reference_post_id)
        now = int(time.time())
        priority = _priority_for_job_type(safe_job_type)
        cur = conn.execute(
            """
            INSERT INTO community_creative_jobs(
                user_id, job_type, reference_post_id, status, progress, priority,
                retry_count, max_retries, next_retry_at, started_at, heartbeat_at, lease_expires_at,
                cancel_requested, cancel_reason,
                implementation_status, request_payload, result_meta,
                created_at, updated_at, agent_run_id
            ) VALUES (?, ?, ?, 'queued', 0, ?, 0, ?, NULL, NULL, NULL, NULL, 0, '', 'ready', ?, '{}', ?, ?, ?)
            ON CONFLICT(agent_run_id) DO NOTHING
            """,
            (
                user_id,
                safe_job_type,
                reference_post_id,
                priority,
                _CREATIVE_RETRY_MAX,
                json.dumps(payload, ensure_ascii=False),
                now,
                now,
                agent_run_id,
            ),
        )
        if cur.rowcount == 0:
            existing = conn.execute(
                "SELECT id FROM community_creative_jobs WHERE agent_run_id = ? AND user_id = ?",
                (agent_run_id, user_id),
            ).fetchone()
            if existing is None:
                raise HTTPException(status_code=409, detail="agent task ownership conflict")
            conn.commit()
            return get_creative_job(user_id, int(existing["id"]))
        job_id = int(cur.lastrowid)
        conn.commit()
    finally:
        conn.close()

    _delete_job_artifacts(job_id)
    _record_job_event(
        job_id=job_id,
        event_type="queued",
        message=f"{safe_job_type} job created",
        payload={"reference_post_id": reference_post_id},
    )
    _enqueue_creative_job(job_id)
    return get_creative_job(user_id=user_id, job_id=job_id)


def creative_queue_snapshot() -> dict[str, object]:
    now = int(time.time())
    failed_after = now - _CREATIVE_FAILED_RECENT_WINDOW_SEC
    events_after = now - _CREATIVE_EVENT_RECENT_WINDOW_SEC
    queue_metrics = (
        _REDIS_QUEUE.metrics(SETTINGS.creative_worker_lease_warn_sec)
        if SETTINGS.creative_queue_backend == "redis"
        else None
    )
    storage_connected = True
    try:
        _OBJECT_STORAGE.preflight()
    except Exception:
        storage_connected = False
    conn = open_db()
    try:
        queued = conn.execute(
            "SELECT COUNT(1) AS c FROM community_creative_jobs WHERE status = 'queued'"
        ).fetchone()
        running = conn.execute(
            "SELECT COUNT(1) AS c FROM community_creative_jobs WHERE status = 'running'"
        ).fetchone()
        failed_recent = conn.execute(
            """
            SELECT COUNT(1) AS c
            FROM community_creative_jobs
            WHERE status = 'failed' AND updated_at >= ?
            """,
            (failed_after,),
        ).fetchone()
        pending_retry = conn.execute(
            """
            SELECT COUNT(1) AS c
            FROM community_creative_jobs
            WHERE status = 'queued' AND next_retry_at IS NOT NULL
            """
        ).fetchone()
        lease_critical = conn.execute(
            """
            SELECT COUNT(1) AS c
            FROM community_creative_jobs
            WHERE status = 'running'
              AND (
                    (lease_expires_at IS NOT NULL AND lease_expires_at <= ?)
                 OR (lease_expires_at IS NULL AND heartbeat_at IS NOT NULL AND heartbeat_at <= ?)
              )
            """,
            (now, now - _CREATIVE_STALE_HEARTBEAT_SEC),
        ).fetchone()
        lease_warning = conn.execute(
            """
            SELECT COUNT(1) AS c
            FROM community_creative_jobs
            WHERE status = 'running'
              AND lease_expires_at IS NOT NULL
              AND lease_expires_at > ?
              AND lease_expires_at <= ?
            """,
            (now, now + max(1, int(SETTINGS.creative_worker_lease_warn_sec))),
        ).fetchone()
        stored_results = conn.execute(
            """
            SELECT COUNT(1) AS c
            FROM community_creative_jobs
            WHERE (
                result_storage_key IS NOT NULL AND trim(result_storage_key) != ''
            ) OR (
                compare_storage_key IS NOT NULL AND trim(compare_storage_key) != ''
            ) OR (
                result_image_path IS NOT NULL AND trim(result_image_path) != ''
            ) OR (
                compare_input_path IS NOT NULL AND trim(compare_input_path) != ''
            )
            """
        ).fetchone()
        recent_events = conn.execute(
            """
            SELECT COUNT(1) AS c
            FROM community_creative_job_events
            WHERE created_at >= ?
            """,
            (events_after,),
        ).fetchone()
        failure_rows = conn.execute(
            """
            SELECT error_code, COUNT(1) AS c
            FROM community_creative_jobs
            WHERE status = 'failed' AND updated_at >= ?
            GROUP BY error_code
            ORDER BY c DESC, error_code ASC
            LIMIT 5
            """,
            (failed_after,),
        ).fetchall()
        workers_local = sum(1 for thread in _JOB_WORKER_THREADS if thread.is_alive())
        workers_active = (
            max(0, queue_metrics.workers_active)
            if queue_metrics is not None
            else max(0, workers_local)
        )
        connected = bool(queue_metrics.connected) if queue_metrics is not None else True
        return {
            "backend": SETTINGS.creative_queue_backend,
            "connected": connected,
            "queue_connectivity": "ok" if connected else "down",
            "storage_connected": storage_connected,
            "queued": max(0, _safe_int(queued["c"] if queued is not None else 0, default=0)),
            "ready": max(
                0,
                (
                    queue_metrics.ready
                    if queue_metrics is not None
                    else _safe_int(queued["c"] if queued is not None else 0, default=0)
                ),
            ),
            "delayed": max(0, queue_metrics.delayed if queue_metrics is not None else 0),
            "running": max(0, _safe_int(running["c"] if running is not None else 0, default=0)),
            "leases_expiring": max(
                0, queue_metrics.leases_expiring if queue_metrics is not None else 0
            ),
            "lease_risk": {
                "critical": max(
                    0,
                    _safe_int(
                        lease_critical["c"] if lease_critical is not None else 0,
                        default=0,
                    ),
                ),
                "warning": max(
                    0,
                    _safe_int(
                        lease_warning["c"] if lease_warning is not None else 0,
                        default=0,
                    ),
                ),
            },
            "failed_recent": max(
                0,
                _safe_int(failed_recent["c"] if failed_recent is not None else 0, default=0),
            ),
            "retry_scheduled": max(
                0,
                _safe_int(pending_retry["c"] if pending_retry is not None else 0, default=0),
            ),
            "stored_results": max(
                0,
                _safe_int(stored_results["c"] if stored_results is not None else 0, default=0),
            ),
            "events_recent": max(
                0,
                _safe_int(recent_events["c"] if recent_events is not None else 0, default=0),
            ),
            "failure_codes_recent": {
                str(row["error_code"] or "unknown"): max(0, _safe_int(row["c"], default=0))
                for row in failure_rows
            },
            "workers": workers_active,
            "workers_active": workers_active,
        }
    finally:
        conn.close()


def recover_stuck_creative_jobs(limit: int = 240, dry_run: bool = False) -> dict[str, int]:
    now = int(time.time())
    safe_limit = max(1, min(int(limit), 2000))
    stale_heartbeat_before = now - _CREATIVE_STALE_HEARTBEAT_SEC
    conn = open_db()
    try:
        stale_running_rows = conn.execute(
            """
            SELECT id
            FROM community_creative_jobs
            WHERE status = 'running'
              AND (
                    (lease_expires_at IS NOT NULL AND lease_expires_at <= ?)
                 OR (lease_expires_at IS NULL AND heartbeat_at IS NOT NULL AND heartbeat_at <= ?)
              )
            ORDER BY COALESCE(lease_expires_at, heartbeat_at) ASC, id ASC
            LIMIT ?
            """,
            (now, stale_heartbeat_before, safe_limit),
        ).fetchall()
        due_queued_rows = conn.execute(
            """
            SELECT id
            FROM community_creative_jobs
            WHERE status = 'queued'
              AND cancel_requested = 0
              AND (next_retry_at IS NULL OR next_retry_at <= ?)
            ORDER BY priority DESC, created_at ASC, id ASC
            LIMIT ?
            """,
            (now, safe_limit),
        ).fetchall()
    finally:
        conn.close()

    due_queued_ids = [int(row["id"]) for row in due_queued_rows]
    summary = {
        "stale_running_found": len(stale_running_rows),
        "queued_due_found": len(due_queued_ids),
        "recovered_running": 0,
        "requeued_due": 0,
        "enqueue_failed": 0,
    }
    if dry_run:
        return summary

    _recover_stale_running_jobs()
    conn = open_db()
    try:
        summary["recovered_running"] = sum(
            conn.execute(
                "SELECT status FROM community_creative_jobs WHERE id = ?", (row["id"],)
            ).fetchone()["status"]
            != "running"
            for row in stale_running_rows
        )
    finally:
        conn.close()

    for job_id in due_queued_ids:
        if _enqueue_creative_job(job_id):
            summary["requeued_due"] += 1
        else:
            summary["enqueue_failed"] += 1
    return summary
