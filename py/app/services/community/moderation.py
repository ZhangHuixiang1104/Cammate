"""举报与内容审核。"""

from __future__ import annotations

import time
from typing import Any

from fastapi import HTTPException

from app.core.database import open_db
from app.models.schemas import (
    CommunityModerationActionRequest,
    CommunityReportCreateRequest,
    CommunityReportView,
)

from .common import (
    _ensure_post_exists,
    _int_or_none,
    _normalize_review,
    _safe_int,
)


def report_post(
    user_id: int, post_id: int, req: CommunityReportCreateRequest
) -> CommunityReportView:
    safe_reason = " ".join((req.reason or "").strip().split())[:80]
    safe_detail = _normalize_review(req.detail_text)
    if not safe_reason:
        raise HTTPException(status_code=400, detail="report reason is empty")
    conn = open_db()
    try:
        _ensure_post_exists(conn, post_id)
        now = int(time.time())
        cur = conn.execute(
            """
            INSERT INTO community_post_reports(
                post_id, reporter_user_id, reason, detail_text, status,
                moderation_action, resolution_note, created_at, resolved_at, resolved_by
            ) VALUES (?, ?, ?, ?, 'pending', '', '', ?, NULL, NULL)
            """,
            (post_id, user_id, safe_reason, safe_detail, now),
        )
        report_id = int(cur.lastrowid)
        conn.commit()
        row = conn.execute(
            """
            SELECT id, post_id, reporter_user_id, reason, detail_text, status,
                   moderation_action, resolution_note, created_at, resolved_at
            FROM community_post_reports
            WHERE id = ?
            """,
            (report_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=500, detail="report creation failed")
        return _row_to_report_view(row)
    finally:
        conn.close()


def list_reports(
    status: str | None = None, limit: int = 50
) -> list[CommunityReportView]:
    safe_status = (status or "").strip().lower()
    safe_limit = max(1, min(int(limit), 100))
    conn = open_db()
    try:
        if safe_status:
            rows = conn.execute(
                """
                SELECT id, post_id, reporter_user_id, reason, detail_text, status,
                       moderation_action, resolution_note, created_at, resolved_at
                FROM community_post_reports
                WHERE status = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (safe_status, safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, post_id, reporter_user_id, reason, detail_text, status,
                       moderation_action, resolution_note, created_at, resolved_at
                FROM community_post_reports
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
        return [_row_to_report_view(row) for row in rows]
    finally:
        conn.close()


def moderate_report(
    admin_user_id: int | None, report_id: int, req: CommunityModerationActionRequest
) -> CommunityReportView:
    now = int(time.time())
    action = req.action
    note = _normalize_review(req.resolution_note)
    conn = open_db()
    try:
        row = conn.execute(
            """
            SELECT id, post_id
            FROM community_post_reports
            WHERE id = ?
            """,
            (report_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="report not found")
        post_id = int(row["post_id"])
        post = conn.execute(
            "SELECT moderation_status FROM community_posts WHERE id = ?", (post_id,)
        ).fetchone()
        if (
            action in {"restore", "hide"}
            and post is not None
            and post["moderation_status"] == "deleted"
        ):
            raise HTTPException(
                status_code=409, detail="deleted posts cannot be restored"
            )
        if action == "hide":
            conn.execute(
                "UPDATE community_posts SET moderation_status = 'hidden' WHERE id = ?",
                (post_id,),
            )
        elif action == "restore":
            conn.execute(
                "UPDATE community_posts SET moderation_status = 'published' WHERE id = ?",
                (post_id,),
            )
        elif action == "delete":
            conn.execute(
                "UPDATE community_posts SET moderation_status = 'deleted' WHERE id = ?",
                (post_id,),
            )

        status = "resolved" if action != "ignore" else "ignored"
        conn.execute(
            """
            UPDATE community_post_reports
            SET status = ?,
                moderation_action = ?,
                resolution_note = ?,
                resolved_at = ?,
                resolved_by = ?
            WHERE id = ?
            """,
            (status, action, note, now, None, report_id),
        )
        conn.commit()
        resolved = conn.execute(
            """
            SELECT id, post_id, reporter_user_id, reason, detail_text, status,
                   moderation_action, resolution_note, created_at, resolved_at
            FROM community_post_reports
            WHERE id = ?
            """,
            (report_id,),
        ).fetchone()
        if resolved is None:
            raise HTTPException(status_code=500, detail="report moderation failed")
        return _row_to_report_view(resolved)
    finally:
        conn.close()


def _row_to_report_view(row: Any) -> CommunityReportView:
    return CommunityReportView(
        id=int(row["id"]),
        post_id=int(row["post_id"]),
        reporter_user_id=int(row["reporter_user_id"]),
        reason=str(row["reason"] or ""),
        detail_text=str(row["detail_text"] or ""),
        status=str(row["status"] or "pending"),
        moderation_action=str(row["moderation_action"] or ""),
        resolution_note=str(row["resolution_note"] or ""),
        created_at=_safe_int(row["created_at"], default=0),
        resolved_at=_int_or_none(row["resolved_at"]),
    )
