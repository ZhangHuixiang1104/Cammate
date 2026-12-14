"""结果文件登记、读取、补偿和过期清理。"""

from __future__ import annotations

import base64
import json
import time
import uuid
from pathlib import Path
from typing import Any

from app.core.config import PROJECT_ROOT, SETTINGS
from app.core.database import open_db
from app.models.schemas import CommunityCreativeJobView

from .common import (
    _int_or_none,
    _safe_int,
)
from .job_policy import (
    _CREATIVE_DEFAULT_PRIORITY,
    _CREATIVE_RESULT_TTL_SEC,
)
from .job_store import (
    _clear_job_lease,
    _raise_if_job_cancel_requested,
    _record_job_event,
)
from .resources import (
    _OBJECT_STORAGE,
)


def _mark_job_success(
    job_id: int,
    request_id: str,
    provider: str,
    model: str,
    implementation_status: str,
    composed_image_base64: str,
    compare_input_base64: str | None,
    placeholder_notes: list[str],
    *,
    attempt_token: str = "",
) -> bool:
    now = int(time.time())
    safe_notes = [
        str(item).strip()[:280] for item in placeholder_notes if str(item).strip()
    ]
    safe_status = (
        implementation_status
        if implementation_status in {"ready", "placeholder"}
        else "ready"
    )
    result_object = compare_object = conn = None
    persisted = False
    artifact_id = uuid.uuid4().hex
    try:
        result_object = _OBJECT_STORAGE.store_image(
            job_id, f"result_{artifact_id}", composed_image_base64
        )
        if result_object is None:
            raise RuntimeError("creative result storage failed: empty result")
        compare_object = _OBJECT_STORAGE.store_image(
            job_id, f"compare_{artifact_id}", compare_input_base64
        )
        if compare_input_base64 and compare_object is None:
            raise RuntimeError("creative comparison storage failed")
        now = int(time.time())
        conn = open_db()
        cur = conn.execute(
            """
            UPDATE community_creative_jobs
            SET status = 'success',
                progress = 100,
                request_payload = '{}',
                implementation_status = ?,
                result_meta = ?,
                result_image_base64 = NULL,
                result_image_path = '',
                result_storage_provider = ?,
                result_storage_key = ?,
                compare_input_base64 = NULL,
                compare_input_path = '',
                compare_storage_provider = ?,
                compare_storage_key = ?,
                mime_type = ?,
                file_size = ?,
                sha256 = ?,
                provider = ?,
                model = ?,
                error_message = '',
                error_code = '',
                request_id = ?,
                placeholder_notes = ?,
                heartbeat_at = ?,
                lease_expires_at = NULL,
                cancel_reason = '',
                updated_at = ?,
                finished_at = ?
            WHERE id = ? AND status = 'running' AND cancel_requested = 0 AND attempt_token = ? AND (attempt_token = '' OR lease_expires_at > ?)
            """,
            (
                safe_status,
                json.dumps(
                    {
                        "provider": provider,
                        "model": model,
                        "implementation_status": safe_status,
                        "storage_mode": "file",
                        "storage_provider": (
                            result_object.provider if result_object else ""
                        ),
                    },
                    ensure_ascii=False,
                ),
                result_object.provider if result_object else "",
                result_object.storage_key if result_object else "",
                compare_object.provider if compare_object else "",
                compare_object.storage_key if compare_object else "",
                result_object.mime_type if result_object else "",
                result_object.file_size if result_object else 0,
                result_object.sha256 if result_object else "",
                provider,
                model,
                request_id,
                json.dumps(safe_notes, ensure_ascii=False),
                now,
                now,
                now,
                job_id,
                attempt_token,
                now,
            ),
        )
        conn.commit()
        persisted = cur.rowcount > 0
        if not persisted:
            _raise_if_job_cancel_requested(job_id, attempt_token=attempt_token)
        if cur.rowcount > 0:
            _clear_job_lease(job_id, attempt_token=attempt_token)
            _record_job_event(
                job_id=job_id,
                event_type="success",
                message="creative job finished successfully",
                payload={
                    "provider": provider,
                    "model": model,
                    "storage_mode": "file",
                    "storage_provider": result_object.provider if result_object else "",
                },
            )
        return cur.rowcount > 0
    finally:
        if conn is not None:
            conn.close()
        if not persisted:
            for stored in (result_object, compare_object):
                if stored is not None:
                    _OBJECT_STORAGE.delete_object(stored.provider, stored.storage_key)


def _creative_job_dir(job_id: int) -> Path:
    return SETTINGS.community_creative_result_dir / f"job_{max(0, int(job_id)):06d}"


def _delete_job_artifacts(
    job_id: int, row: Any | None = None, *, include_legacy_directory: bool = True
) -> None:
    if row is not None:
        for provider_key in (
            ("result_storage_provider", "result_storage_key"),
            ("compare_storage_provider", "compare_storage_key"),
        ):
            provider = str(row[provider_key[0]] or "").strip()
            storage_key = str(row[provider_key[1]] or "").strip()
            if provider and storage_key:
                _OBJECT_STORAGE.delete_object(
                    provider=provider, storage_key=storage_key
                )

    if not include_legacy_directory:
        return
    job_dir = _creative_job_dir(job_id)
    if not job_dir.exists():
        return
    for path in job_dir.glob("*"):
        try:
            if path.is_file():
                path.unlink()
        except Exception:
            continue
    try:
        job_dir.rmdir()
    except Exception:
        pass


def _load_stored_image_base64(
    provider_or_path: str, storage_key: str | None = None
) -> str | None:
    if storage_key is not None:
        return _OBJECT_STORAGE.load_base64(
            provider=provider_or_path, storage_key=storage_key
        )
    raw_path = provider_or_path
    path = _resolve_creative_result_path(raw_path)
    if path is None or not path.exists():
        return None
    return base64.b64encode(path.read_bytes()).decode("utf-8")


def _resolve_creative_result_path(raw_path: str) -> Path | None:
    raw = str(raw_path or "").strip()
    if not raw:
        return None
    path = Path(raw)
    resolved = path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve()
    base_dir = SETTINGS.community_creative_result_dir.resolve()
    if base_dir not in resolved.parents:
        return None
    return resolved


def _delete_local_creative_path(raw_path: str) -> bool:
    path = _resolve_creative_result_path(raw_path)
    if path is None:
        return True
    if not path.exists():
        return True
    try:
        path.unlink()
    except Exception:
        return False

    base_dir = SETTINGS.community_creative_result_dir.resolve()
    parent = path.parent
    while parent != base_dir and parent.exists():
        try:
            parent.rmdir()
        except Exception:
            break
        parent = parent.parent
    return True


def _row_to_creative_job_view(row: Any) -> CommunityCreativeJobView:
    safe_type = str(row["job_type"] or "compose")
    if safe_type not in {"compose", "cocreate", "remake_guide"}:
        safe_type = "compose"

    safe_status = str(row["status"] or "queued")
    if safe_status not in {"queued", "running", "success", "failed", "canceled"}:
        safe_status = "queued"

    safe_impl = str(row["implementation_status"] or "ready")
    if safe_impl not in {"ready", "placeholder"}:
        safe_impl = "ready"

    placeholder_notes: list[str] = []
    raw_notes = str(row["placeholder_notes"] or "[]")
    try:
        parsed = json.loads(raw_notes)
        if isinstance(parsed, list):
            placeholder_notes = [str(item) for item in parsed if str(item).strip()]
    except Exception:
        placeholder_notes = []

    provider = str(row["provider"] or "")
    model = str(row["model"] or "")
    storage_mode = "database"
    if not provider or not model:
        meta_raw = str(row["result_meta"] or "{}")
        try:
            meta = json.loads(meta_raw) if meta_raw.strip() else {}
            if isinstance(meta, dict):
                provider = provider or str(meta.get("provider") or "")
                model = model or str(meta.get("model") or "")
                storage_mode = str(meta.get("storage_mode") or "database")
        except Exception:
            pass

    result_image = str(row["result_image_base64"] or "") or None
    compare_image = str(row["compare_input_base64"] or "") or None
    result_storage_provider = str(row["result_storage_provider"] or "").strip()
    result_storage_key = str(row["result_storage_key"] or "").strip()
    compare_storage_provider = str(row["compare_storage_provider"] or "").strip()
    compare_storage_key = str(row["compare_storage_key"] or "").strip()
    result_path = str(row["result_image_path"] or "").strip()
    compare_path = str(row["compare_input_path"] or "").strip()
    if result_image is None and result_storage_provider and result_storage_key:
        result_image = _load_stored_image_base64(
            result_storage_provider, result_storage_key
        )
    if compare_image is None and compare_storage_provider and compare_storage_key:
        compare_image = _load_stored_image_base64(
            compare_storage_provider, compare_storage_key
        )
    if result_image is None and result_path:
        result_image = _load_stored_image_base64(result_path)
    if compare_image is None and compare_path:
        compare_image = _load_stored_image_base64(compare_path)
    if result_storage_key or compare_storage_key or result_path or compare_path:
        storage_mode = (
            "file"
            if not (row["result_image_base64"] or row["compare_input_base64"])
            else "hybrid"
        )

    from providers.image_diagnostics import public_failure
    public_code,public_message=public_failure(str(row['error_code'] or ''),str(row['error_message'] or ''))
    return CommunityCreativeJobView(
        job_id=int(row["id"]),
        job_type=safe_type,  # type: ignore[arg-type]
        status=safe_status,  # type: ignore[arg-type]
        progress=max(0, min(100, _safe_int(row["progress"], default=0))),
        priority=max(
            1, min(999, _safe_int(row["priority"], default=_CREATIVE_DEFAULT_PRIORITY))
        ),
        retry_count=max(0, _safe_int(row["retry_count"], default=0)),
        max_retries=max(0, _safe_int(row["max_retries"], default=0)),
        next_retry_at=_int_or_none(row["next_retry_at"]),
        started_at=_int_or_none(row["started_at"]),
        heartbeat_at=_int_or_none(row["heartbeat_at"]),
        lease_expires_at=_int_or_none(row["lease_expires_at"]),
        cancel_reason=str(row["cancel_reason"] or ""),
        implementation_status=safe_impl,  # type: ignore[arg-type]
        provider=provider,
        model=model,
        composed_image_base64=result_image,
        compare_input_base64=compare_image,
        storage_mode=(
            storage_mode
            if storage_mode in {"database", "file", "hybrid"}
            else "database"
        ),  # type: ignore[arg-type]
        error_code=public_code,
        placeholder_notes=placeholder_notes,
        error_message=public_message,
        request_id=str(row["request_id"] or ""),
        created_at=_safe_int(row["created_at"], default=0),
        updated_at=_safe_int(row["updated_at"], default=0),
        finished_at=_int_or_none(row["finished_at"]),
    )


def cleanup_expired_creative_objects(
    ttl_sec: int | None = None,
    batch: int = 120,
    dry_run: bool = False,
) -> dict[str, int]:
    safe_ttl = max(3600, int(ttl_sec or _CREATIVE_RESULT_TTL_SEC))
    cutoff = int(time.time()) - safe_ttl
    conn = open_db()
    try:
        rows = conn.execute(
            """SELECT id FROM community_creative_jobs
               WHERE status IN ('success', 'failed', 'canceled') AND (
                   (request_payload != '{}' AND
                       (status IN ('success', 'canceled') OR COALESCE(finished_at, updated_at) <= ?))
                   OR (COALESCE(finished_at, updated_at) <= ? AND (
                       result_storage_key != '' OR compare_storage_key != ''
                       OR result_image_path != '' OR compare_input_path != ''
                       OR result_image_base64 IS NOT NULL OR compare_input_base64 IS NOT NULL)))
               ORDER BY COALESCE(finished_at, updated_at), id LIMIT ?""",
            (cutoff, cutoff, max(1, min(int(batch), 2000))),
        ).fetchall()
        summary = {"scanned": len(rows), "deleted": 0, "failed": 0, "skipped": 0}
        if dry_run:
            return summary
        for candidate in rows:
            # Hold the write lock so a manual retry cannot claim images being purged.
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM community_creative_jobs WHERE id = ?", (candidate["id"],)
            ).fetchone()
            if row is None or row["status"] not in {"success", "failed", "canceled"}:
                conn.commit()
                summary["skipped"] += 1
                continue
            job_id = int(row["id"])
            expired = _safe_int(row["finished_at"] or row["updated_at"]) <= cutoff
            if row["status"] in {"success", "canceled"} or expired:
                conn.execute(
                    "UPDATE community_creative_jobs SET request_payload = '{}' WHERE id = ?",
                    (job_id,),
                )
            deleted_all = True
            if expired:
                from .generation_recovery import cleanup
                cleanup(conn, job_id)
                for prefix in ("result", "compare"):
                    provider = str(row[f"{prefix}_storage_provider"] or "")
                    key = str(row[f"{prefix}_storage_key"] or "")
                    if provider and key:
                        deleted_all = (
                            _OBJECT_STORAGE.delete_object(provider, key) and deleted_all
                        )
                for key in ("result_image_path", "compare_input_path"):
                    if row[key]:
                        deleted_all = (
                            _delete_local_creative_path(str(row[key])) and deleted_all
                        )
                conn.execute(
                    """UPDATE community_creative_jobs
                       SET result_image_base64 = NULL, compare_input_base64 = NULL,
                           status = CASE WHEN status = 'success' AND job_type IN ('compose', 'cocreate')
                                         THEN 'failed' ELSE status END,
                           error_code = CASE WHEN status = 'success' AND job_type IN ('compose', 'cocreate')
                                             THEN 'result_expired' ELSE error_code END,
                           error_message = CASE WHEN status = 'success' AND job_type IN ('compose', 'cocreate')
                                                THEN '任务图片已过期，请重新选择图片并创建任务' ELSE error_message END
                       WHERE id = ?""",
                    (job_id,),
                )
                if deleted_all:
                    conn.execute(
                        """UPDATE community_creative_jobs SET result_storage_provider = '', result_storage_key = '',
                           compare_storage_provider = '', compare_storage_key = '',
                           result_image_path = '', compare_input_path = '' WHERE id = ?""",
                        (job_id,),
                    )
            conn.commit()
            summary["deleted" if deleted_all else "failed"] += 1
            _record_job_event(
                job_id=job_id,
                event_type="cleanup_deleted" if deleted_all else "cleanup_failed",
                message=(
                    "terminal input purged; expired objects cleaned"
                    if deleted_all
                    else "expired object deletion failed"
                ),
                payload={"ttl_sec": safe_ttl, "expired": expired},
            )
        from .creation_assets import cleanup_expired
        from .creation_media import cleanup_previews
        cleanup_expired(batch)
        cleanup_previews()
        return summary
    finally:
        conn.close()
