from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_user
from app.models.schemas import AuthUser, SceneDetectRequest, SceneDetectResponse
from app.services.image_validation import validate_image_base64
from scene_detector import get_scene_detector
from app.vision.runtime import detect, VisionBusy

router = APIRouter(prefix="/scene", tags=["scene"])
logger = logging.getLogger("app.scene")


@router.post("/detect", response_model=SceneDetectResponse)
async def detect_scene(
    req: SceneDetectRequest,
    _: AuthUser = Depends(require_user),
) -> SceneDetectResponse:
    raw = validate_image_base64(req.image_base64)
    try:
        result = await detect(raw, capture_mode=req.client_context.capture_mode,
                              scene_hint=req.client_context.scene_hint, factory=get_scene_detector)
    except VisionBusy:
        raise HTTPException(429, "场景分析繁忙，请使用下一帧", headers={"Retry-After": "1"})
    logger.info(
        "scene.detect scene=%s conf=%.2f mode=%s has_bbox=%s",
        result.scene,
        result.confidence,
        result.mode,
        bool(result.bbox_norm),
    )
    return SceneDetectResponse(
        scene=result.scene,
        confidence=result.confidence,
        mode=result.mode,
        bbox_norm=result.bbox_norm,
        center_norm=result.center_norm,
    )
