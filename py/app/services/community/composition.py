"""Cloud-only composition. No subject detection, matting, collage or local fallback."""
from __future__ import annotations

import asyncio
import logging
import time

from app.models.schemas import (CommunityComposeRequest, CommunityComposeResponse,
                               CommunityCocreateComposeRequest, CommunityCocreateComposeResponse)
from providers.image_edit_provider import DoubaoImageEditProvider
from providers.image_errors import ImageGenerationError
from providers.composition_prompts import build_composition_prompt
from .generation_recovery import dispatched
from .job_policy import _CREATIVE_PROVIDER_TIMEOUT_SEC
from .job_store import _update_job_progress
from .scene_input import resolve_scene

logger = logging.getLogger("app.community")


async def _generate(req, people: list[str], job_id: int | None, attempt_token: str):
    started = time.perf_counter()
    _update_job_progress(job_id, 24, attempt_token=attempt_token)
    # File access is off the event loop; no inference or pixel-level composition runs here.
    scene_image, scene, place = await asyncio.to_thread(resolve_scene, req)
    provider = DoubaoImageEditProvider(config_prefix="COMMUNITY_IMAGE", fallback_prefix="ARK_IMAGE")
    if not str(provider.api_key).strip():
        raise ImageGenerationError("云端图片生成服务未配置，请配置Seedream后重试",
                                   code="image_configuration", retryable=False)
    prompt = build_composition_prompt(len(people), place, req.creative_prompt)
    _update_job_progress(job_id, 42, attempt_token=attempt_token)
    logger.info("composition.prepared job=%s people=%d source=%s elapsed_ms=%d", job_id, len(people),
                "upload" if req.reference_image_base64 else "community",
                int((time.perf_counter() - started) * 1000))
    from .creation_assets import capture
    await asyncio.to_thread(capture,job_id,attempt_token,scene_image,people)
    dispatched(job_id, attempt_token)
    try:
        result = await asyncio.wait_for(provider.compose(
            person_images=people, scene_image=scene_image, prompt=prompt,
            progress_callback=lambda value: _update_job_progress(job_id, value, attempt_token=attempt_token),
        ), timeout=_CREATIVE_PROVIDER_TIMEOUT_SEC)
    except ImageGenerationError:
        raise
    except Exception as exc:
        # A paid request may have reached the provider. Never silently regenerate it.
        raise ImageGenerationError("云端生成结果待核查，请勿重复提交",
                                   code="image_outcome_unknown", retryable=False) from exc
    _update_job_progress(job_id, 98, attempt_token=attempt_token)
    logger.info("composition.finished job=%s people=%d elapsed_ms=%d", job_id, len(people),
                int((time.perf_counter() - started) * 1000))
    return result


async def _compose_core(req: CommunityComposeRequest, job_id: int | None = None,
                        *, attempt_token: str = "") -> CommunityComposeResponse:
    result = await _generate(req, [req.person_image_base64], job_id, attempt_token)
    return CommunityComposeResponse(composed_image_base64=result.image_base64,
        provider=result.provider, model=result.model, implementation_status="ready",
        compare_input_base64=req.person_image_base64)


async def _cocreate_core(req: CommunityCocreateComposeRequest, job_id: int | None = None,
                         *, attempt_token: str = "") -> CommunityCocreateComposeResponse:
    result = await _generate(req, [req.person_a_image_base64, req.person_b_image_base64], job_id, attempt_token)
    return CommunityCocreateComposeResponse(composed_image_base64=result.image_base64,
        provider=result.provider, model=result.model, implementation_status="ready",
        compare_input_base64=req.person_a_image_base64)
