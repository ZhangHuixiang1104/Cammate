"""参考作品推荐、候选回退与排序规则。"""

from __future__ import annotations

import math
import time
from typing import Any

from app.core.config import SETTINGS
from app.core.database import open_db
from app.models.schemas import (
    CommunityRecommendationsResponse,
    CommunityRecommendationView,
)

from .common import (
    _normalize_place_tag,
    _normalize_scene_type,
    _safe_int,
)
from .posts import (
    _ensure_seed_posts_if_needed,
    _record_bulk_post_signals,
    _row_to_post_view,
)


def recommendations(
    user_id: int,
    place_tag: str | None,
    scene_type: str | None,
    limit: int | None,
) -> CommunityRecommendationsResponse:
    _ensure_seed_posts_if_needed()
    normalized_place = (
        _normalize_place_tag(place_tag or "") if (place_tag or "").strip() else None
    )
    normalized_scene = (
        _normalize_scene_type(scene_type or "general") if scene_type else None
    )
    safe_limit = (
        limit if limit is not None else SETTINGS.community_recommend_limit_default
    )
    safe_limit = max(1, min(safe_limit, 32))

    # SQLite MVP 阶段先拉取固定窗口再在应用层计算分数，便于快速迭代规则。
    # 后续迁移 MySQL 后可下推到 SQL 做排序与回退，降低应用层开销。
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
            LIMIT 500
            """,
            (user_id,),
        ).fetchall()

        if not rows:
            return CommunityRecommendationsResponse(items=[])

        post_ids = [int(row["id"]) for row in rows]
        signal_map: dict[int, float] = {}
        if post_ids:
            placeholders = ",".join("?" for _ in post_ids)
            signal_rows = conn.execute(
                f"""
                SELECT
                    post_id,
                    SUM(
                        CASE signal_type
                            WHEN 'impression' THEN 0.20
                            WHEN 'open' THEN 0.45
                            WHEN 'like' THEN 0.90
                            WHEN 'comment' THEN 1.25
                            ELSE 0.10
                        END * value
                    ) AS heat
                FROM community_post_signals
                WHERE post_id IN ({placeholders})
                GROUP BY post_id
                """,
                tuple(post_ids),
            ).fetchall()
            signal_map = {
                int(row["post_id"]): float(row["heat"] or 0.0) for row in signal_rows
            }

        preference_rows = conn.execute(
            """
            SELECT p.scene_type, p.place_tag, COUNT(1) AS c
            FROM community_post_signals s
            JOIN community_posts p ON p.id = s.post_id
            WHERE s.user_id = ?
              AND s.signal_type IN ('open', 'like', 'comment')
            GROUP BY p.scene_type, p.place_tag
            ORDER BY c DESC
            LIMIT 60
            """,
            (user_id,),
        ).fetchall()
        preference_scene: dict[str, int] = {}
        preference_place: dict[str, int] = {}
        for pref in preference_rows:
            scene_key = str(pref["scene_type"] or "")
            place_key = str(pref["place_tag"] or "")
            count = max(0, _safe_int(pref["c"], default=0))
            preference_scene[scene_key] = preference_scene.get(scene_key, 0) + count
            preference_place[place_key] = preference_place.get(place_key, 0) + count

        scored: list[tuple[Any, float, float]] = []
        now = int(time.time())
        for row in rows:
            match = _match_score(
                post_place=str(row["place_tag"] or ""),
                post_scene=str(row["scene_type"] or ""),
                place_filter=normalized_place,
                scene_filter=normalized_scene,
            )
            freshness = _freshness_score(now=now, created_at=int(row["created_at"]))
            rating_component = max(0, min(5, int(row["rating"] or 0))) / 5.0
            heat = (
                math.log1p(max(0.0, float(signal_map.get(int(row["id"]), 0.0)))) / 2.5
            )
            preference = 0.0
            preference += (
                min(1.0, preference_scene.get(str(row["scene_type"] or ""), 0) / 8.0)
                * 0.6
            )
            preference += (
                min(1.0, preference_place.get(str(row["place_tag"] or ""), 0) / 6.0)
                * 0.4
            )
            final_score = (
                (0.50 * match)
                + (0.20 * rating_component)
                + (0.10 * freshness)
                + (0.12 * min(1.0, heat))
                + (0.08 * min(1.0, preference))
            )
            scored.append((row, match, final_score))

        candidates, reason_template = _select_candidates_by_fallback(
            scored=scored,
            place_filter=normalized_place,
            scene_filter=normalized_scene,
        )
        candidates.sort(
            key=lambda item: (item[2], int(item[0]["created_at"])), reverse=True
        )
        items = []
        for row, _, score in candidates[:safe_limit]:
            items.append(
                CommunityRecommendationView(
                    post=_row_to_post_view(conn, row),
                    score=max(0.0, min(1.0, round(score, 4))),
                    reason=reason_template,
                )
            )
        _record_bulk_post_signals(
            conn,
            user_id=user_id,
            post_ids=[item.post.id for item in items],
            signal_type="impression",
        )
        conn.commit()
        return CommunityRecommendationsResponse(items=items)
    finally:
        conn.close()


def _match_score(
    post_place: str, post_scene: str, place_filter: str | None, scene_filter: str | None
) -> float:
    # V1 推荐维度只包含地点与场景类型，姿势（pose）维度暂未接入。
    place_match = (
        bool(place_filter)
        and post_place.strip().lower() == place_filter.strip().lower()
    )
    scene_match = (
        bool(scene_filter)
        and post_scene.strip().lower() == scene_filter.strip().lower()
    )
    if place_filter and scene_filter:
        if place_match and scene_match:
            return 1.0
        if place_match or scene_match:
            return 0.7
        return 0.4
    if place_filter:
        return 1.0 if place_match else 0.4
    if scene_filter:
        return 1.0 if scene_match else 0.4
    return 0.4


def _select_candidates_by_fallback(
    scored: list[tuple[Any, float, float]],
    place_filter: str | None,
    scene_filter: str | None,
) -> tuple[list[tuple[Any, float, float]], str]:
    if place_filter and scene_filter:
        full = [item for item in scored if abs(item[1] - 1.0) < 1e-6]
        if full:
            return full, "地点与类型均匹配"
        single = [item for item in scored if abs(item[1] - 0.7) < 1e-6]
        if single:
            return single, "地点或类型匹配"
        return scored, "为你推荐高评分热门作品"
    if place_filter or scene_filter:
        matched = [item for item in scored if abs(item[1] - 1.0) < 1e-6]
        if matched:
            return matched, "筛选条件匹配"
        return scored, "筛选结果不足，展示热门作品"
    return scored, "综合热门推荐"


def _freshness_score(now: int, created_at: int) -> float:
    age_sec = max(0, now - created_at)
    age_days = age_sec / 86400.0
    return math.exp(-math.log(2) * (age_days / 30.0))
