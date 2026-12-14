"""Owner-scoped tombstones and retryable file cleanup; paid-operation ledgers survive."""

from contextlib import closing
from hashlib import sha256
import time

from fastapi import HTTPException
from app.core.config import SETTINGS
from app.core.database import open_db
from .resources import _OBJECT_STORAGE


def ensure_schema(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS creative_job_deletions (
        job_id INTEGER PRIMARY KEY REFERENCES community_creative_jobs(id),
        user_id INTEGER NOT NULL REFERENCES users(id), deleted_at INTEGER NOT NULL,
        purge_after INTEGER NOT NULL, purged_at INTEGER, last_error TEXT NOT NULL DEFAULT '')"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_creation_purge ON creative_job_deletions(purged_at,purge_after)"
    )


def delete_many(user_id: int, job_ids: list[int]) -> dict:
    ids = list(dict.fromkeys(job_ids))
    if not ids or len(ids) > 100 or any(value <= 0 for value in ids):
        raise HTTPException(422, "请选择1到100条创作记录")
    marks = ",".join("?" for _ in ids)
    now = int(time.time())
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            f"SELECT id,status FROM community_creative_jobs WHERE user_id=? AND id IN ({marks})",
            (user_id, *ids),
        ).fetchall()
        if len(rows) != len(ids):
            raise HTTPException(404, "记录不存在或无权删除")
        for row in rows:
            # Invalidate the old worker token immediately. Allow its bounded
            # network call to settle before clearing checkpoint/input files.
            grace = 180 if row["status"] == "running" else 0
            conn.execute(
                """INSERT OR IGNORE INTO creative_job_deletions
                (job_id,user_id,deleted_at,purge_after) VALUES(?,?,?,?)""",
                (row["id"], user_id, now, now + grace),
            )
            conn.execute(
                """UPDATE community_creative_jobs SET
                cancel_requested=1, attempt_token='', lease_expires_at=NULL,
                status=CASE WHEN status IN ('queued','running') THEN 'canceled' ELSE status END,
                cancel_reason='deleted by owner', request_payload='{}',next_retry_at=NULL
                WHERE id=? AND user_id=?""",
                (row["id"], user_id),
            )
    return {"deleted_ids": ids, "cleanup": "scheduled"}


def _delete_object_unless_published(conn, provider, key):
    if not provider or not key:
        return True
    path = (
        str((SETTINGS.community_creative_result_dir / key).resolve())
        if provider == "local"
        else None
    )
    if (
        path
        and conn.execute(
            "SELECT 1 FROM community_posts WHERE image_path=? LIMIT 1", (path,)
        ).fetchone()
    ):
        return True  # The independent published copy/reference belongs to the post.
    return _OBJECT_STORAGE.delete_object(provider, key)


def purge_pending(batch: int = 20) -> int:
    from .job_results import _delete_local_creative_path

    now, completed = int(time.time()), 0
    with closing(open_db()) as conn:
        candidates = conn.execute(
            """SELECT job_id FROM creative_job_deletions
            WHERE purged_at IS NULL AND purge_after<=? ORDER BY deleted_at LIMIT ?""",
            (now, max(1, min(batch, 100))),
        ).fetchall()
    for candidate in candidates:
        with closing(open_db()) as conn, conn:
            row = conn.execute(
                "SELECT * FROM community_creative_jobs WHERE id=?", (candidate["job_id"],)
            ).fetchone()
            assets = conn.execute(
                "SELECT * FROM creative_job_assets WHERE job_id=?", (row["id"],)
            ).fetchall()
            success = True
            for prefix in ("result", "compare"):
                success = (
                    _delete_object_unless_published(
                        conn, row[prefix + "_storage_provider"], row[prefix + "_storage_key"]
                    )
                    and success
                )
            for column in ("result_image_path", "compare_input_path"):
                path = row[column]
                if (
                    path
                    and not conn.execute(
                        "SELECT 1 FROM community_posts WHERE image_path=?", (path,)
                    ).fetchone()
                ):
                    success = _delete_local_creative_path(path) and success
            for asset in assets:
                success = (
                    _delete_object_unless_published(
                        conn, asset["storage_provider"], asset["storage_key"]
                    )
                    and success
                )
            if not success:
                conn.execute(
                    "UPDATE creative_job_deletions SET last_error='storage_cleanup_failed',purge_after=? WHERE job_id=?",
                    (now + 30, row["id"]),
                )
                continue
            _clear_previews(row, assets)
            from .generation_recovery import _path

            operation = conn.execute(
                "SELECT operation_id FROM creative_generation_operations WHERE job_id=?",
                (row["id"],),
            ).fetchone()
            if operation:
                _path(row["id"], operation["operation_id"]).unlink(missing_ok=True)
            # The tombstone already fences writers. Acquire the short write
            # transaction only after potentially slow storage operations.
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM creative_job_assets WHERE job_id=?", (row["id"],))
            conn.execute(
                """UPDATE community_creative_jobs SET result_image_base64=NULL,
                compare_input_base64=NULL,result_storage_provider='',result_storage_key='',
                compare_storage_provider='',compare_storage_key='',result_image_path='',compare_input_path='',
                result_meta='{}',placeholder_notes='[]',error_message='' WHERE id=?""",
                (row["id"],),
            )
            conn.execute(
                "UPDATE creative_job_deletions SET purged_at=?,last_error='' WHERE job_id=?",
                (now, row["id"]),
            )
            completed += 1
    return completed


def _clear_previews(row, assets):
    identities = [
        (
            "result",
            (row["sha256"], row["result_storage_key"], row["result_image_path"], row["updated_at"]),
        )
    ]
    identities += [(asset["role"], (asset["sha256"], asset["storage_key"])) for asset in assets]
    directory = SETTINGS.community_creative_result_dir / ".previews"
    for role, identity in identities:
        for variant in ("thumb", "preview"):
            key = sha256(
                repr((row["user_id"], row["id"], role, variant, identity, "webp-v1")).encode()
            ).hexdigest()
            (directory / (key + ".webp")).unlink(missing_ok=True)
