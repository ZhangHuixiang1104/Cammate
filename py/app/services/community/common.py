"""社区输入规范化、校验和数值转换。"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.core.config import SETTINGS

_VALID_SCENE_TYPES = {
    "portrait",
    "general",
    "landscape",
    "food",
    "night",
    "pet",
    "flower",
}


_VALID_POST_TYPES = {"normal", "relay"}


def _normalize_scene_type(scene_type: str) -> str:
    value = (scene_type or "").strip().lower()
    if value not in _VALID_SCENE_TYPES:
        return "general"
    return value


def _normalize_post_type(post_type: str) -> str:
    value = (post_type or "").strip().lower()
    if value not in _VALID_POST_TYPES:
        return "normal"
    return value


def _normalize_source_type(source_type: str) -> str:
    value = (source_type or "").strip().lower()
    if value in {"feedback_flow", "direct"}:
        return value
    return "feedback_flow"


def _normalize_place_tag(text: str) -> str:
    compact = " ".join((text or "").strip().split())
    return compact[:48]


def _normalize_caption(text: str) -> str:
    compact = " ".join((text or "").strip().split())
    return compact[:280]


def _normalize_review(text: str) -> str:
    compact = " ".join((text or "").strip().split())
    return compact[:280]


def _ensure_safe_text(text: str) -> None:
    normalized = (text or "").strip().lower()
    if not normalized:
        return
    for bad in SETTINGS.community_blocked_words:
        if bad and bad in normalized:
            raise HTTPException(status_code=400, detail="text contains blocked words")


def _ensure_post_exists(conn: Any, post_id: int) -> Any:
    row = conn.execute(
        "SELECT id, moderation_status FROM community_posts WHERE id = ?",
        (post_id,),
    ).fetchone()
    if row is not None and row["moderation_status"] == "deleted":
        raise HTTPException(
            status_code=404,
            detail="reference post deleted; select another reference image",
        )
    if row is None or row["moderation_status"] != "published":
        raise HTTPException(status_code=404, detail="community post not found")
    return row


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except Exception:
        return None
