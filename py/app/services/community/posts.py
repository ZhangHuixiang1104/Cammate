"""作品发布、信息流、点赞、评论和作品数据映射。"""

from __future__ import annotations

import time
from threading import Lock
from typing import Any

from fastapi import HTTPException

from app.core.config import SETTINGS
from app.core.database import open_db
from app.models.schemas import (
    CommunityCommentsResponse,
    CommunityCommentView,
    CommunityDeleteResponse,
    CommunityDirectPublishRequest,
    CommunityFeedResponse,
    CommunityLikeResponse,
    CommunityPostView,
    CommunityPublishRequest,
    CommunityRelayParentSummary,
    CommunityRelayPublishRequest,
)
from app.services.community_seed import seed_demo_content

from .common import (
    _ensure_post_exists,
    _ensure_safe_text,
    _int_or_none,
    _normalize_caption,
    _normalize_place_tag,
    _normalize_post_type,
    _normalize_review,
    _normalize_scene_type,
    _normalize_source_type,
    _safe_int,
)
from .media import (
    _delete_uploaded_community_image,
    _prepare_jpeg_bytes,
    _resolve_community_image_path,
    _save_upload_image,
)

from .photo_dimensions import save_dimensions

_SEED_LOCK = Lock()


def publish_post(user_id: int, req: CommunityPublishRequest) -> CommunityPostView:
    place_tag = _normalize_place_tag(req.place_tag)
    scene_type = _normalize_scene_type(req.scene_type)
    image_bytes = _prepare_jpeg_bytes(
        req.image_base64, max_side=SETTINGS.community_upload_max_side
    )
    image_mime_type = "image/jpeg"

    conn = open_db()
    try:
        feedback = conn.execute(
            "SELECT id, user_id, rating, review_text FROM feedback WHERE id = ?",
            (req.feedback_id,),
        ).fetchone()
        if feedback is None:
            raise HTTPException(status_code=404, detail="feedback not found")
        if int(feedback["user_id"]) != user_id:
            raise HTTPException(
                status_code=403, detail="feedback does not belong to current user"
            )

        review_text = str(feedback["review_text"] or "").strip()
        _ensure_safe_text(place_tag)
        _ensure_safe_text(review_text)

        upload_path = _save_upload_image(image_bytes)
        now = int(time.time())
        cur = conn.execute(
            """
            INSERT INTO community_posts(
                user_id, feedback_id, image_path, image_blob, image_mime_type, scene_type, place_tag,
                rating, review_text, caption, post_type, source_type,
                relay_parent_post_id, style_template_post_id,
                like_count, comment_count, created_at, moderation_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'normal', 'feedback_flow', NULL, NULL, 0, 0, ?, 'published')
            """,
            (
                user_id,
                req.feedback_id,
                str(upload_path),
                image_bytes,
                image_mime_type,
                scene_type,
                place_tag,
                int(feedback["rating"]),
                review_text,
                "",
                now,
            ),
        )
        post_id = int(cur.lastrowid)
        save_dimensions(conn, post_id, image_bytes)
        conn.commit()
    finally:
        conn.close()

    return get_post_or_404(post_id, current_user_id=user_id)


def publish_direct_post(
    user_id: int, req: CommunityDirectPublishRequest
) -> CommunityPostView:
    scene_type = _normalize_scene_type(req.scene_type)
    post_type = _normalize_post_type(req.post_type)
    place_tag = _normalize_place_tag(req.place_tag)
    caption = _normalize_caption(req.caption)
    review_text = _normalize_review(req.review_text)
    rating = int(req.rating) if req.rating is not None else 0
    relay_parent_post_id = (
        int(req.relay_parent_post_id) if req.relay_parent_post_id else None
    )
    style_template_post_id = (
        int(req.style_template_post_id) if req.style_template_post_id else None
    )

    if post_type == "relay" and relay_parent_post_id is None:
        raise HTTPException(
            status_code=400, detail="relay_parent_post_id required for relay post"
        )

    _ensure_safe_text(place_tag)
    _ensure_safe_text(caption)
    _ensure_safe_text(review_text)

    image_bytes = _prepare_jpeg_bytes(
        req.image_base64, max_side=SETTINGS.community_upload_max_side
    )
    image_mime_type = "image/jpeg"

    conn = open_db()
    try:
        if relay_parent_post_id is not None:
            _ensure_post_exists(conn, relay_parent_post_id)
        if style_template_post_id is not None:
            _ensure_post_exists(conn, style_template_post_id)

        feedback_id: int | None = None
        if _community_posts_feedback_id_required(conn):
            # 兼容历史数据库：如果 feedback_id 仍是 NOT NULL，暂时保留兜底写入。
            # TODO(cammate-v1.2): 清理历史库后移除该兼容分支。
            feedback_id = _create_synthetic_feedback_for_direct(
                conn=conn,
                user_id=user_id,
                scene=scene_type,
                rating=rating,
                review_text=review_text,
                style_template_post_id=style_template_post_id,
            )

        upload_path = _save_upload_image(image_bytes)
        now = int(time.time())
        cur = conn.execute(
            """
            INSERT INTO community_posts(
                user_id, feedback_id, image_path, image_blob, image_mime_type, scene_type, place_tag,
                rating, review_text, caption, post_type, source_type,
                relay_parent_post_id, style_template_post_id,
                like_count, comment_count, created_at, moderation_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'direct', ?, ?, 0, 0, ?, 'published')
            """,
            (
                user_id,
                feedback_id,
                str(upload_path),
                image_bytes,
                image_mime_type,
                scene_type,
                place_tag,
                rating,
                review_text,
                caption,
                post_type,
                relay_parent_post_id,
                style_template_post_id,
                now,
            ),
        )
        post_id = int(cur.lastrowid)
        save_dimensions(conn, post_id, image_bytes)
        conn.commit()
    finally:
        conn.close()

    return get_post_or_404(post_id, current_user_id=user_id)


def publish_relay_post(
    user_id: int, req: CommunityRelayPublishRequest
) -> CommunityPostView:
    direct_req = CommunityDirectPublishRequest(
        image_base64=req.image_base64,
        place_tag=req.place_tag,
        scene_type=req.scene_type,
        caption=req.caption,
        review_text=req.review_text,
        rating=req.rating,
        post_type="relay",
        relay_parent_post_id=req.relay_parent_post_id,
        style_template_post_id=req.style_template_post_id,
    )
    return publish_direct_post(user_id=user_id, req=direct_req)


def get_post_or_404(
    post_id: int, current_user_id: int | None = None
) -> CommunityPostView:
    user_id = int(current_user_id or 0)
    conn = open_db()
    try:
        row = conn.execute(
            """
            SELECT
                p.id, p.user_id, u.nickname AS user_nickname, p.feedback_id, p.scene_type, p.place_tag,
                p.rating, p.review_text, p.caption, p.post_type, p.source_type,
                p.relay_parent_post_id, p.style_template_post_id,
                p.like_count, p.comment_count, p.created_at, p.image_width, p.image_height,
                EXISTS(
                    SELECT 1 FROM community_post_likes l
                    WHERE l.post_id = p.id AND l.user_id = ?
                ) AS liked_by_me
            FROM community_posts p
            JOIN users u ON u.id = p.user_id
            WHERE p.id = ? AND p.moderation_status = 'published'
            """,
            (user_id, post_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="community post not found")
        return _row_to_post_view(conn, row)
    finally:
        conn.close()


def list_feed(user_id: int, offset: int, limit: int) -> CommunityFeedResponse:
    _ensure_seed_posts_if_needed()
    safe_offset = max(0, offset)
    safe_limit = max(1, min(limit, 50))
    query_limit = safe_limit + 1

    conn = open_db()
    try:
        rows = conn.execute(
            """
            SELECT
                p.id, p.user_id, u.nickname AS user_nickname, p.feedback_id, p.scene_type, p.place_tag,
                p.rating, p.review_text, p.caption, p.post_type, p.source_type,
                p.relay_parent_post_id, p.style_template_post_id,
                p.like_count, p.comment_count, p.created_at, p.image_width, p.image_height,
                EXISTS(
                    SELECT 1 FROM community_post_likes l
                    WHERE l.post_id = p.id AND l.user_id = ?
                ) AS liked_by_me
            FROM community_posts p
            JOIN users u ON u.id = p.user_id
            WHERE p.moderation_status = 'published'
            ORDER BY p.created_at DESC, p.id DESC
            LIMIT ? OFFSET ?
            """,
            (user_id, query_limit, safe_offset),
        ).fetchall()

        visible_rows = rows[:safe_limit]
        has_more = len(rows) > safe_limit
        items = [_row_to_post_view(conn, row) for row in visible_rows]
        _record_bulk_post_signals(
            conn,
            user_id=user_id,
            post_ids=[item.id for item in items],
            signal_type="impression",
        )
        conn.commit()
        return CommunityFeedResponse(
            items=items, next_offset=safe_offset + len(items), has_more=has_more
        )
    finally:
        conn.close()


def like_post(user_id: int, post_id: int) -> CommunityLikeResponse:
    conn = open_db()
    try:
        _ensure_post_exists(conn, post_id)
        now = int(time.time())
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO community_post_likes(post_id, user_id, created_at)
            VALUES (?, ?, ?)
            """,
            (post_id, user_id, now),
        )
        if cur.rowcount > 0:
            _record_post_signal(
                conn, user_id=user_id, post_id=post_id, signal_type="like"
            )
        like_count = _refresh_post_like_count(conn, post_id)
        conn.commit()
        return CommunityLikeResponse(post_id=post_id, liked=True, like_count=like_count)
    finally:
        conn.close()


def unlike_post(user_id: int, post_id: int) -> CommunityLikeResponse:
    conn = open_db()
    try:
        _ensure_post_exists(conn, post_id)
        conn.execute(
            "DELETE FROM community_post_likes WHERE post_id = ? AND user_id = ?",
            (post_id, user_id),
        )
        like_count = _refresh_post_like_count(conn, post_id)
        conn.commit()
        return CommunityLikeResponse(
            post_id=post_id, liked=False, like_count=like_count
        )
    finally:
        conn.close()


def delete_post(user_id: int, post_id: int) -> CommunityDeleteResponse:
    raw_image_path = ""
    conn = open_db()
    try:
        row = conn.execute(
            "SELECT id, user_id, image_path FROM community_posts WHERE id = ?",
            (post_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="community post not found")
        if int(row["user_id"]) != user_id:
            raise HTTPException(
                status_code=403, detail="post does not belong to current user"
            )

        raw_image_path = str(row["image_path"] or "").strip()

        conn.execute("DELETE FROM community_post_likes WHERE post_id = ?", (post_id,))
        conn.execute(
            "DELETE FROM community_post_comments WHERE post_id = ?", (post_id,)
        )
        conn.execute("DELETE FROM community_post_signals WHERE post_id = ?", (post_id,))
        conn.execute(
            "UPDATE community_posts SET relay_parent_post_id = NULL WHERE relay_parent_post_id = ?",
            (post_id,),
        )
        conn.execute(
            "UPDATE community_posts SET style_template_post_id = NULL WHERE style_template_post_id = ?",
            (post_id,),
        )
        conn.execute(
            """UPDATE community_posts
               SET moderation_status = 'deleted', image_path = '', image_blob = NULL,
                   image_mime_type = '', relay_parent_post_id = NULL, style_template_post_id = NULL
               WHERE id = ?""",
            (post_id,),
        )
        conn.commit()
    finally:
        conn.close()

    _delete_uploaded_community_image(raw_image_path)
    return CommunityDeleteResponse(ok=True)


def list_comments(
    user_id: int, post_id: int, offset: int = 0, limit: int = 80
) -> CommunityCommentsResponse:
    safe_offset = max(0, int(offset))
    safe_limit = max(1, min(int(limit), 80))
    query_limit = safe_limit + 1

    conn = open_db()
    try:
        _ensure_post_exists(conn, post_id)
        rows = conn.execute(
            """
            SELECT
                c.id, c.post_id, c.user_id, u.nickname AS user_nickname,
                c.text, c.created_at
            FROM community_post_comments c
            JOIN users u ON u.id = c.user_id
            WHERE c.post_id = ?
            ORDER BY c.created_at DESC, c.id DESC
            LIMIT ? OFFSET ?
            """,
            (post_id, query_limit, safe_offset),
        ).fetchall()

        has_more = len(rows) > safe_limit
        visible_rows = rows[:safe_limit]
        next_offset = safe_offset + len(visible_rows)

        return CommunityCommentsResponse(
            items=[
                CommunityCommentView(
                    id=int(row["id"]),
                    post_id=int(row["post_id"]),
                    user_id=int(row["user_id"]),
                    user_nickname=str(row["user_nickname"]),
                    text=str(row["text"] or ""),
                    created_at=int(row["created_at"]),
                    can_delete=int(row["user_id"]) == user_id,
                )
                for row in visible_rows
            ],
            next_offset=next_offset,
            has_more=has_more,
        )
    finally:
        conn.close()


def add_comment(user_id: int, post_id: int, text: str) -> CommunityCommentView:
    safe_text = (text or "").strip()
    if not safe_text:
        raise HTTPException(status_code=400, detail="comment text is empty")
    _ensure_safe_text(safe_text)

    conn = open_db()
    try:
        _ensure_post_exists(conn, post_id)
        now = int(time.time())
        cur = conn.execute(
            """
            INSERT INTO community_post_comments(post_id, user_id, text, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (post_id, user_id, safe_text, now),
        )
        comment_id = int(cur.lastrowid)
        _record_post_signal(
            conn, user_id=user_id, post_id=post_id, signal_type="comment"
        )
        _refresh_post_comment_count(conn, post_id)

        row = conn.execute(
            """
            SELECT
                c.id, c.post_id, c.user_id, u.nickname AS user_nickname,
                c.text, c.created_at
            FROM community_post_comments c
            JOIN users u ON u.id = c.user_id
            WHERE c.id = ?
            """,
            (comment_id,),
        ).fetchone()
        conn.commit()
        if row is None:
            raise HTTPException(status_code=500, detail="comment creation failed")

        return CommunityCommentView(
            id=int(row["id"]),
            post_id=int(row["post_id"]),
            user_id=int(row["user_id"]),
            user_nickname=str(row["user_nickname"]),
            text=str(row["text"] or ""),
            created_at=int(row["created_at"]),
            can_delete=True,
        )
    finally:
        conn.close()


def delete_comment(user_id: int, comment_id: int) -> CommunityDeleteResponse:
    conn = open_db()
    try:
        row = conn.execute(
            "SELECT id, post_id, user_id FROM community_post_comments WHERE id = ?",
            (comment_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="comment not found")
        if int(row["user_id"]) != user_id:
            raise HTTPException(
                status_code=403, detail="comment does not belong to current user"
            )

        post_id = int(row["post_id"])
        conn.execute("DELETE FROM community_post_comments WHERE id = ?", (comment_id,))
        _refresh_post_comment_count(conn, post_id)
        conn.commit()
        return CommunityDeleteResponse(ok=True)
    finally:
        conn.close()


def load_post_image(post_id: int, user_id: int | None = None) -> tuple[bytes, str]:
    # Compatibility entry point: model/reference reads do not count as human views.
    from .post_media import read_post_image
    image = read_post_image(post_id)
    return image.body, image.media_type


def _row_to_post_view(conn: Any, row: Any) -> CommunityPostView:
    relay_parent_id = _int_or_none(row["relay_parent_post_id"])
    relay_summary = (
        _load_relay_parent_summary(conn, relay_parent_id) if relay_parent_id else None
    )

    rating = _safe_int(row["rating"], default=0)
    if rating < 0:
        rating = 0
    if rating > 5:
        rating = 5

    return CommunityPostView(
        id=int(row["id"]),
        user_id=int(row["user_id"]),
        user_nickname=str(row["user_nickname"]),
        feedback_id=_int_or_none(row["feedback_id"]),
        image_url=f"/community/posts/{int(row['id'])}/image",
        image_width=row["image_width"] if "image_width" in row.keys() else None,
        image_height=row["image_height"] if "image_height" in row.keys() else None,
        scene_type=str(row["scene_type"]),
        place_tag=str(row["place_tag"]),
        rating=rating,
        review_text=str(row["review_text"] or ""),
        caption=str(row["caption"] or ""),
        post_type=_normalize_post_type(str(row["post_type"] or "normal")),
        source_type=_normalize_source_type(str(row["source_type"] or "feedback_flow")),
        like_count=max(0, _safe_int(row["like_count"], default=0)),
        comment_count=max(0, _safe_int(row["comment_count"], default=0)),
        liked_by_me=bool(_safe_int(row["liked_by_me"], default=0)),
        style_template_post_id=_int_or_none(row["style_template_post_id"]),
        relay_parent_summary=relay_summary,
        created_at=int(row["created_at"]),
    )


def _load_relay_parent_summary(
    conn: Any, parent_post_id: int
) -> CommunityRelayParentSummary | None:
    row = conn.execute(
        """
        SELECT
            p.id, p.scene_type, p.place_tag,
            u.nickname AS user_nickname
        FROM community_posts p
        JOIN users u ON u.id = p.user_id
        WHERE p.id = ? AND p.moderation_status = 'published'
        """,
        (parent_post_id,),
    ).fetchone()
    if row is None:
        return None
    return CommunityRelayParentSummary(
        id=int(row["id"]),
        user_nickname=str(row["user_nickname"]),
        place_tag=str(row["place_tag"] or ""),
        scene_type=str(row["scene_type"] or "general"),
        image_url=f"/community/posts/{int(row['id'])}/image",
    )


def _create_synthetic_feedback_for_direct(
    conn: Any,
    user_id: int,
    scene: str,
    rating: int,
    review_text: str,
    style_template_post_id: int | None,
) -> int:
    now = int(time.time())
    safe_rating_for_feedback = max(1, min(5, rating if rating > 0 else 3))
    tip_text = "社区主动发布"
    if style_template_post_id:
        tip_text = f"社区主动发布（模板 {style_template_post_id}）"

    cur = conn.execute(
        """
        INSERT INTO feedback(
            user_id, rating, scene, tip_text, photo_uri,
            is_retouch, review_text, session_meta, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            safe_rating_for_feedback,
            scene,
            tip_text,
            None,
            0,
            review_text,
            "{}",
            now,
        ),
    )
    return int(cur.lastrowid)


def _community_posts_feedback_id_required(conn: Any) -> bool:
    row = conn.execute(
        """
        SELECT "notnull"
        FROM pragma_table_info('community_posts')
        WHERE lower(name) = 'feedback_id'
        LIMIT 1
        """
    ).fetchone()
    if row is None:
        return False
    return int(row["notnull"]) == 1


def _refresh_post_like_count(conn: Any, post_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(1) AS c FROM community_post_likes WHERE post_id = ?",
        (post_id,),
    ).fetchone()
    count = int(row["c"]) if row is not None else 0
    conn.execute(
        "UPDATE community_posts SET like_count = ? WHERE id = ?", (count, post_id)
    )
    return count


def _refresh_post_comment_count(conn: Any, post_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(1) AS c FROM community_post_comments WHERE post_id = ?",
        (post_id,),
    ).fetchone()
    count = int(row["c"]) if row is not None else 0
    conn.execute(
        "UPDATE community_posts SET comment_count = ? WHERE id = ?", (count, post_id)
    )
    return count


def _ensure_seed_posts_if_needed() -> None:
    if not SETTINGS.community_seed_enabled:
        return
    if SETTINGS.community_seed_count <= 0:
        return

    with _SEED_LOCK:
        conn = open_db()
        try:
            row = conn.execute(
                "SELECT COUNT(1) AS c FROM community_posts WHERE moderation_status = 'published'"
            ).fetchone()
            existing_count = int(row["c"]) if row is not None else 0
            if existing_count > 0:
                return
            inserted = seed_demo_content(
                conn,
                reset=False,
                max_posts=None,
            )
            if inserted <= 0:
                return
            conn.commit()
        finally:
            conn.close()


def _record_post_signal(
    conn: Any,
    user_id: int,
    post_id: int,
    signal_type: str,
    value: float = 1.0,
    dwell_ms: int = 0,
) -> None:
    if user_id <= 0:
        return
    conn.execute(
        """
        INSERT INTO community_post_signals(post_id, user_id, signal_type, value, dwell_ms, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            post_id,
            user_id,
            (signal_type or "event").strip().lower()[:32],
            float(value),
            max(0, int(dwell_ms)),
            int(time.time()),
        ),
    )


def _record_bulk_post_signals(
    conn: Any, user_id: int, post_ids: list[int], signal_type: str
) -> None:
    for post_id in post_ids:
        _record_post_signal(
            conn, user_id=user_id, post_id=int(post_id), signal_type=signal_type
        )
