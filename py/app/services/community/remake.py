"""参考作品复拍指导与姿态分析。"""

from __future__ import annotations

import base64

from app.core.config import SETTINGS
from app.models.schemas import (
    CommunityRemakeAnalyzeRequest,
    CommunityRemakeAnalyzeResponse,
    CommunityRemakeGuideRequest,
    CommunityRemakeGuideResponse,
)
from app.vision.remake_analyzer import get_pose_remake_analyzer

from .common import (
    _normalize_scene_type,
)
from .job_store import (
    _record_creative_job,
)
from .media import (
    _load_reference_image_meta,
    _prepare_jpeg_bytes,
)
from .posts import (
    get_post_or_404,
)

_REMAKE_ANALYZER = get_pose_remake_analyzer()


def remake_guide(
    user_id: int, req: CommunityRemakeGuideRequest
) -> CommunityRemakeGuideResponse:
    template_post = get_post_or_404(req.template_post_id, current_user_id=user_id)
    shot_script = _build_remake_script(
        scene_type=template_post.scene_type,
        place_tag=template_post.place_tag,
        post_type=template_post.post_type,
    )
    camera_hint = _build_camera_hint(template_post.scene_type, template_post.place_tag)
    pose_hint = _build_pose_hint(
        scene_type=template_post.scene_type,
        place_tag=template_post.place_tag,
        post_type=template_post.post_type,
    )
    framing_hint = _build_framing_hint(
        scene_type=template_post.scene_type,
        place_tag=template_post.place_tag,
        post_type=template_post.post_type,
    )
    timing_hint = _build_timing_hint(template_post.scene_type, template_post.place_tag)
    alignment_checks = _build_alignment_checks(
        scene_type=template_post.scene_type,
        post_type=template_post.post_type,
    )

    _record_creative_job(
        user_id=user_id,
        job_type="remake_guide",
        reference_post_id=req.template_post_id,
        implementation_status="ready",
        request_payload={},
        result_meta={
            "steps": len(shot_script),
            "pose_hint": pose_hint,
            "framing_hint": framing_hint,
            "timing_hint": timing_hint,
            "alignment_checks": alignment_checks,
        },
    )

    return CommunityRemakeGuideResponse(
        template_post=template_post,
        shot_script=shot_script,
        camera_hint=camera_hint,
        pose_hint=pose_hint,
        framing_hint=framing_hint,
        timing_hint=timing_hint,
        alignment_checks=alignment_checks,
        implementation_status="ready",
        placeholder_notes=[
            "当前为规则驱动的复刻指导卡，已补充姿态、构图和时机提示。",
            "下一步会继续接入人体关键点匹配与实时姿态纠偏。",
        ],
    )


def remake_analyze(
    user_id: int, req: CommunityRemakeAnalyzeRequest
) -> CommunityRemakeAnalyzeResponse:
    candidate_bytes = _prepare_jpeg_bytes(
        req.candidate_image_base64, SETTINGS.community_upload_max_side
    )
    template_post = get_post_or_404(req.template_post_id, current_user_id=user_id)
    reference_path, scene, _ = _load_reference_image_meta(req.template_post_id)
    analysis = _REMAKE_ANALYZER.analyze(
        template_bytes=reference_path.read_bytes(),
        candidate_base64=base64.b64encode(candidate_bytes).decode("ascii"),
        scene_hint=scene or template_post.scene_type,
    )
    _record_creative_job(
        user_id=user_id,
        job_type="remake_guide",
        reference_post_id=req.template_post_id,
        implementation_status=analysis.implementation_status,
        request_payload={"mode": "analyze"},
        result_meta={
            "pose_score": analysis.pose_score,
            "framing_score": analysis.framing_score,
            "alignment_score": analysis.alignment_score,
            "mismatch_hints": analysis.mismatch_hints,
        },
    )
    return CommunityRemakeAnalyzeResponse(
        template_post_id=req.template_post_id,
        pose_score=analysis.pose_score,
        framing_score=analysis.framing_score,
        alignment_score=analysis.alignment_score,
        mismatch_hints=analysis.mismatch_hints,
        implementation_status=analysis.implementation_status,  # type: ignore[arg-type]
        placeholder_notes=analysis.placeholder_notes,
    )


def _build_remake_script(scene_type: str, place_tag: str, post_type: str) -> list[str]:
    scene = _normalize_scene_type(scene_type)
    base = [
        f"先到 {place_tag or '目标地点'}，找到与参考图同方向的主光源。",
        "将人物放在画面三分线附近，先拍一张中景确认层次。",
        "保持手机水平，先锁定曝光再微调构图。",
    ]
    if scene == "portrait":
        base.append("让人物肩线与镜头略成 30°，下巴轻微收紧，连拍 3 张挑最佳表情。")
    elif scene == "landscape":
        base.append("优先保留前景引导线，主体位于远中近层次交汇位置。")
    elif scene == "night":
        base.append("夜景先降低 0.3~0.7EV，避免高光过曝，再拍一张慢速稳拍版本。")
    elif scene == "food":
        base.append("美食场景保持 45° 俯拍，餐具与背景元素尽量简洁。")
    else:
        base.append("每次横向平移半步拍一张，优先选择背景最干净的一版。")

    if post_type == "relay":
        base.append("这是接力模板，建议保留相同站位但更换手部动作形成接力感。")
    return base


def _build_camera_hint(scene_type: str, place_tag: str) -> str:
    scene = _normalize_scene_type(scene_type)
    if scene == "portrait":
        return f"{place_tag or '当前地点'} 推荐 1.2x~1.6x 焦段，人物与背景保持 2~4 米距离。"
    if scene == "landscape":
        return f"{place_tag or '当前地点'} 推荐 0.8x~1.0x 焦段，地平线放在上 1/3。"
    if scene == "night":
        return f"{place_tag or '当前地点'} 推荐先锁曝光再拍，避免霓虹灯区域过曝。"
    if scene == "food":
        return f"{place_tag or '当前地点'} 推荐固定机位后微调摆盘，保持画面留白。"
    return f"{place_tag or '当前地点'} 推荐先拍中景，再拍近景，方便做同款复刻选择。"


def _build_pose_hint(scene_type: str, place_tag: str, post_type: str) -> str:
    scene = _normalize_scene_type(scene_type)
    if scene == "portrait":
        hint = f"{place_tag or '当前地点'} 建议人物肩线与镜头略成角度，手臂动作尽量打开，别贴紧身体。"
    elif scene == "landscape":
        hint = "风景复刻优先找一个停顿动作，比如回头、抬手或缓慢行走，避免僵直站桩。"
    elif scene == "night":
        hint = "夜景建议动作更稳，停顿 1 秒再按快门，表情和光影都会更完整。"
    elif scene == "food":
        hint = "美食复刻建议只保留手部动作，比如倒奶、夹菜或举杯，避免主体太杂。"
    else:
        hint = "通用场景建议先站稳重心，再用手部和视线补情绪，动作越简单越耐看。"
    if post_type == "relay":
        hint += " 接力图可以保留站位，只换手势或视线方向。"
    return hint


def _build_framing_hint(scene_type: str, place_tag: str, post_type: str) -> str:
    scene = _normalize_scene_type(scene_type)
    if scene == "portrait":
        hint = "人物头顶留白不要过大，脚下保留一点环境，会更像真实现场。"
    elif scene == "landscape":
        hint = (
            f"{place_tag or '这个地点'} 建议保留前景引导线或树枝边框，让远景更有层次。"
        )
    elif scene == "night":
        hint = "夜景尽量把最亮的灯牌留在画面边缘，不要正顶在人物头后。"
    elif scene == "food":
        hint = "食物主体占画面 60% 左右最稳，桌面杂物尽量压到四角。"
    else:
        hint = "先拍一张中景确认主体位置，再决定要不要往前收近一点。"
    if post_type == "relay":
        hint += " 接力图记得保留上一张最有辨识度的结构元素。"
    return hint


def _build_timing_hint(scene_type: str, place_tag: str) -> str:
    scene = _normalize_scene_type(scene_type)
    if scene == "night":
        return f"{place_tag or '当前地点'} 最适合蓝调到入夜前 15 分钟，颜色会更柔和。"
    if scene == "portrait":
        return "人像尽量挑风停的间隙连拍 3 张，表情和发丝更容易稳定。"
    if scene == "landscape":
        return "风景复刻建议多等 3 到 5 分钟观察云层和高光变化，再决定最终机位。"
    if scene == "food":
        return "美食建议在刚上桌、蒸汽还在的时候先拍主图，再补细节。"
    return "先拍一张确认构图，再微调位置和曝光，第二张往往更稳。"


def _build_alignment_checks(scene_type: str, post_type: str) -> list[str]:
    scene = _normalize_scene_type(scene_type)
    checks = [
        "确认手机水平，避免建筑或海平线倾斜。",
        "先看背景边缘是否干净，再让主体进入画面。",
        "曝光先保高光，再微调主体亮度。",
    ]
    if scene == "portrait":
        checks.append("人物头顶不要切太紧，手肘和手掌尽量完整入镜。")
    elif scene == "landscape":
        checks.append("检查前景、主体、远景是否至少形成两层以上关系。")
    elif scene == "night":
        checks.append("亮部灯牌不要爆白，暗部人物不要完全糊掉。")
    elif scene == "food":
        checks.append("桌面边缘和餐具线条尽量整齐，避免无关纸巾抢画面。")
    if post_type == "relay":
        checks.append("接力复刻时保留原图最核心的站位或方向线。")
    return checks
