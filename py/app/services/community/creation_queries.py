"""Bounded, owner-scoped task history without loading image payloads."""

from app.core.database import open_db
from .creation_info import title, result_kind, media_status
from providers.image_diagnostics import public_failure


def list_creations(
    user_id: int, limit: int = 20, before: int | None = None, status: str = "all"
) -> dict:
    groups = {
        "all": None,
        "active": ("queued", "running"),
        "success": ("success",),
        "unfinished": ("failed", "canceled"),
    }
    if status not in groups:
        from fastapi import HTTPException

        raise HTTPException(422, "无效记录筛选")
    allowed = groups[status]
    status_sql = (
        "" if allowed is None else " AND j.status IN (" + ",".join("?" for _ in allowed) + ")"
    )
    conn = open_db()
    try:
        rows = conn.execute(
            f"""SELECT j.id AS job_id,j.job_type,j.status,j.progress,j.created_at,j.updated_at,
                      j.finished_at,j.error_message,j.implementation_status,j.agent_run_id,
                      p.id AS reference_post_id,p.place_tag,p.caption,j.error_code,j.result_storage_key,j.result_image_path,
                      (j.result_image_base64 IS NOT NULL AND j.result_image_base64<>'') AS legacy_result
               FROM community_creative_jobs j
               LEFT JOIN community_posts p ON p.id=j.reference_post_id AND p.moderation_status='published'
               WHERE j.user_id=? AND NOT EXISTS(SELECT 1 FROM creative_job_deletions d WHERE d.job_id=j.id) AND (? IS NULL OR j.id<?)
               {status_sql} ORDER BY j.id DESC LIMIT ?""",
            (user_id, before, before, *(allowed or ()), limit + 1),
        ).fetchall()
        more = len(rows) > limit
        items = []
        for row in rows[:limit]:
            value = dict(row)
            value["title"] = title(row["job_type"])
            value["result_kind"] = result_kind(row["job_type"])
            value["media_status"] = media_status(row)
            value["thumbnail_url"] = (
                f"/agent/jobs/{row['job_id']}/image?variant=thumb"
                if value["media_status"] == "available"
                else None
            )
            value["error_code"], value["error_message"] = public_failure(
                row["error_code"], row["error_message"] or ""
            )
            for name in ("result_storage_key", "result_image_path", "legacy_result"):
                value.pop(name, None)
            items.append(value)
        return {"items": items, "next_cursor": items[-1]["job_id"] if more and items else None}
    finally:
        conn.close()
