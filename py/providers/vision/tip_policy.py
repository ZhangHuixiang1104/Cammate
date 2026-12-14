"""Suggestion history, similarity and redundant movement rules."""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any


def _history_tips(client_context: dict[str, Any]) -> list[str]:
    tips: list[str] = []
    recent = client_context.get("recent_tip_texts")
    if isinstance(recent, list):
        for item in recent:
            text = str(item or "").strip()
            if text:
                tips.append(text[:80])
    previous_tip = str(client_context.get("previous_tip_text") or "").strip()
    if previous_tip:
        tips.append(previous_tip[:80])
    deduped: list[str] = []
    for tip in tips:
        if tip not in deduped:
            deduped.append(tip)
    return deduped[-4:]


def _is_duplicate_tip_against_recent(tip: str, recent_tips: list[str]) -> bool:
    text = str(tip or "").strip()
    if not text:
        return True
    for old_tip in recent_tips:
        if _tip_too_similar(text, old_tip):
            return True
    return False


def _tip_too_similar(current_tip: str, previous_tip: str) -> bool:
    current = _normalize_tip_text(current_tip)
    previous = _normalize_tip_text(previous_tip)
    if not current or not previous:
        return False
    if current == previous or current in previous or previous in current:
        return True

    # Catch paraphrase variants with different wording but same intent.
    ratio = SequenceMatcher(None, current, previous).ratio()
    if ratio >= 0.66:
        return True

    current_topics = _tip_topics(current)
    previous_topics = _tip_topics(previous)
    if current_topics and previous_topics:
        if current_topics == previous_topics:
            return True
        if len(current_topics.intersection(previous_topics)) >= 2:
            return True
        if "thirds" in current_topics and "thirds" in previous_topics:
            return True
        if "center" in current_topics and "center" in previous_topics:
            return True
        if (
            "exposure" in current_topics
            and "exposure" in previous_topics
            and ratio >= 0.42
        ):
            return True

    keywords = (
        "三分",
        "九宫格",
        "构图",
        "曝光",
        "居中",
        "留白",
        "背景",
        "角度",
        "机位",
        "姿态",
        "光线",
        "水平",
    )
    overlap = sum(1 for k in keywords if k in current and k in previous)
    return overlap >= 2


def _normalize_tip_text(text: str) -> str:
    return (
        text.strip()
        .replace("，", "")
        .replace("。", "")
        .replace("、", "")
        .replace(" ", "")
        .lower()
    )


def _tip_topics(text: str) -> set[str]:
    topics: set[str] = set()
    groups: list[tuple[str, tuple[str, ...]]] = [
        ("thirds", ("三分", "九宫格", "交点", "构图")),
        ("center", ("居中", "中央", "中心")),
        ("exposure", ("曝光", "高光", "阴影", "亮度")),
        ("lighting", ("光线", "侧光", "逆光", "补光")),
        ("background", ("背景", "干扰", "杂物", "留白")),
        ("angle", ("机位", "角度", "下蹲", "俯拍", "仰拍", "平移")),
        ("horizon", ("水平", "地平线", "倾斜")),
        ("subject", ("主体", "分离", "突出")),
        ("pose", ("姿态", "站姿", "抬头", "眼神")),
        ("stability", ("稳住", "防抖", "稳定")),
        ("move", ("左移", "右移", "上移", "下移", "靠近", "后退", "平移")),
    ]
    for name, words in groups:
        if any(w in text for w in words):
            topics.add(name)
    return topics


def _should_reject_redundant_move(
    events: list[dict[str, Any]], client_context: dict[str, Any]
) -> bool:
    subject = client_context.get("subject_center_norm")
    if not isinstance(subject, list) or len(subject) < 2:
        return False
    try:
        sx = float(subject[0])
        sy = float(subject[1])
    except Exception:
        return False

    target: list[float] | None = None
    tip_text = ""
    for event in events:
        if event.get("type") == "strategy":
            point = event.get("target_point_norm")
            if isinstance(point, list) and len(point) >= 2:
                target = point
        if event.get("type") == "ui":
            tip_text = str(event.get("text", ""))
    if target is None:
        return False
    try:
        tx = float(target[0])
        ty = float(target[1])
    except Exception:
        return False

    dx = tx - sx
    dy = ty - sy
    dist = (dx * dx + dy * dy) ** 0.5
    if dist > 0.06:
        return False
    move_tokens = (
        "放在", "移到", "移至", "靠近", "居中", "三分", "交点", "左移", "右移", "上移", "下移",
    )
    return any(token in tip_text for token in move_tokens)


def _extract_strategy_grid(events: list[dict[str, Any]]) -> str:
    for event in events:
        if event.get("type") == "strategy":
            return str(event.get("grid", "none"))
    return "none"


def _extract_ui_tip(events: list[dict[str, Any]]) -> str:
    for event in events:
        if event.get("type") == "ui":
            return str(event.get("text", ""))
    return ""
