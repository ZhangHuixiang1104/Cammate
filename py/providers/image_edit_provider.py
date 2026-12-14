from __future__ import annotations

import asyncio
import base64
import io
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException
from PIL import Image, ImageOps

from providers.image_errors import ImageGenerationError
from providers.image_diagnostics import upstream_problem, rejection
from app.core.config import load_runtime_env
from app.services.image_validation import decode_image_base64, open_validated_image
from providers.retouch_prompts import build_retouch_prompt

logger = logging.getLogger("uvicorn.error")


@dataclass
class RetouchResult:
    image_base64: str
    provider: str
    model: str


@dataclass(frozen=True)
class SourceImageGeometry:
    size: tuple[int, int]
    orientation: str


class DoubaoImageEditProvider:
    def __init__(
        self, config_prefix: str = "ARK_IMAGE", fallback_prefix: str | None = None
    ) -> None:
        load_runtime_env()
        self.config_prefix = config_prefix.strip().upper()
        self.fallback_prefix = (
            fallback_prefix.strip().upper() if fallback_prefix else None
        )
        self.api_url = self._cfg_str(
            "API_URL",
            "https://ark.cn-beijing.volces.com/api/v3/images/generations",
        )
        self.api_key = self._cfg_str("API_KEY", "")
        self.model = self._cfg_str("MODEL", "doubao-seedream-5-0-260128")
        self.timeout_sec = self._env_float("TIMEOUT_SEC", 120.0, 10.0, 180.0)
        self.size = self._cfg_str("SIZE", "2K")
        self.response_format = self._env_choice(
            "RESPONSE_FORMAT", "url", {"url", "b64_json"}
        )
        self.sequential = self._env_choice(
            "SEQUENTIAL", "disabled", {"enabled", "disabled"}
        )
        self.watermark = self._env_bool("WATERMARK", True)
        self.stream = self._env_bool("STREAM", False)
        self.max_input_side = self._env_int("MAX_INPUT_SIDE", 2048, 1024, 4096)
        self.jpeg_quality = self._env_int("JPEG_QUALITY", 94, 70, 98)
        self.portrait_strength_floor = self._env_float(
            "PORTRAIT_MIN_STRENGTH", 0.48, 0.20, 0.80
        )

    async def compose(
        self, person_images: list[str], scene_image: str, prompt: str,
        progress_callback: Callable[[int], None] | None = None,
    ) -> RetouchResult:
        if len(person_images) not in (1, 2) or not prompt.strip():
            raise ImageGenerationError("请选择一或两张人物图及一张场景图",
                                       code="image_request_invalid", retryable=False)
        # Scene is the canvas reference. Person images always precede it in the API array.
        return await self.retouch(image_base64=scene_image, preset="natural", strength=.5,
            scene_hint="general", reference_images=[*person_images, scene_image],
            progress_callback=progress_callback, _composition_prompt=prompt)

    async def retouch(
        self,
        image_base64: str,
        preset: str,
        strength: float,
        scene_hint: str | None,
        custom_prompt: str | None = None,
        progress_callback: Callable[[int], None] | None = None,
        image_bytes: bytes | None = None,
        reference_images: list[str] | None = None,
        *, _composition_prompt: str | None = None,
    ) -> RetouchResult:

        start_ts = time.perf_counter()
        logger.info(
            "retouch.provider.start model=%s preset=%s scene=%s strength=%.2f custom=%s size=%s format=%s",
            self.model,
            preset,
            scene_hint or "-",
            strength,
            bool((custom_prompt or "").strip()),
            self.size,
            self.response_format,
        )
        upload_base64, prep_meta = await asyncio.to_thread(
            self._prepare_image_for_upload, image_base64, image_bytes)
        if not self.api_key:
            raise ImageGenerationError(
                "云端图片生成服务未配置", code="image_configuration", retryable=False
            )
        source_geometry = SourceImageGeometry(
            size=prep_meta["source_size"],
            orientation=prep_meta["source_orientation"],
        )
        if prep_meta["resized"]:
            logger.info("retouch.input resized_to_2k max_side=%d", self.max_input_side)
        logger.info(
            "retouch.provider.prepared resized=%s source_size=%s orientation=%s input_chars=%d upload_chars=%d",
            prep_meta["resized"],
            source_geometry.size,
            source_geometry.orientation,
            len(image_base64 or ""),
            len(upload_base64 or ""),
        )
        prompt = _composition_prompt if _composition_prompt is not None else self._build_prompt(
            preset=preset,
            strength=strength,
            scene_hint=scene_hint,
            custom_prompt=custom_prompt,
        )
        logger.info(
            "retouch.provider.prompt preview=%s",
            prompt.replace("\n", " ").strip()[:240],
        )
        self._emit_progress(progress_callback, 56)

        parsed = urlparse(self.api_url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
        ):
            raise ImageGenerationError(
                "图片生成接口配置无效", code="image_configuration", retryable=False
            )
        base_payload = {
            "model": self.model,
            "prompt": prompt,
            "response_format": self.response_format,
            "size": self.size,
            "watermark": self.watermark,
        }
        # New Seedream models do not accept the old group-generation option.
        # Omit disabled/default options instead of sending unsupported fields.
        if self.sequential != "disabled":
            base_payload["sequential_image_generation"] = self.sequential
        if self.stream:
            base_payload["stream"] = True
        if reference_images is not None:
            if not 2 <= len(reference_images) <= 10:
                raise ImageGenerationError(
                    "融合需要2到10张参考图",
                    code="image_request_invalid",
                    retryable=False,
                )
            async def prepare_reference(item):
                # The scene was already prepared for canvas metadata. Reuse those bytes.
                if item == image_base64:
                    return "data:image/jpeg;base64," + upload_base64
                value, _ = await asyncio.to_thread(self._prepare_image_for_upload, item)
                return "data:image/jpeg;base64," + value
            images = await asyncio.gather(*(prepare_reference(item) for item in reference_images))
            payload_candidates = [{**base_payload, "image": images}]
        else:
            payload_candidates = [{**base_payload, "image": "data:image/jpeg;base64," + upload_base64}]
        logger.info("image.edit.prepared images=%d elapsed_ms=%d", len(reference_images) if reference_images else 1,
                    int((time.perf_counter() - start_ts) * 1000))
        headers = {
            "Authorization": "Bearer " + self.api_key,
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout_sec, connect=8.0, write=30.0, pool=5.0), trust_env=False, follow_redirects=False
        ) as client:
            for index, payload in enumerate(payload_candidates):
                accepted = False
                try:
                    self._emit_progress(progress_callback, 62)
                    network_started = time.perf_counter()
                    response = await client.post(
                        self.api_url, headers=headers, json=payload
                    )
                    response.raise_for_status()
                    accepted = True
                    logger.info("image.edit.cloud_response elapsed_ms=%d", int((time.perf_counter() - network_started) * 1000))
                    data = response.json()
                    if not isinstance(data, dict):
                        raise ValueError("invalid image response")
                    self._emit_progress(progress_callback, 78)
                    download_started = time.perf_counter()
                    encoded = await self._extract_image_base64(
                        client, data, progress_callback=progress_callback
                    )
                    if not encoded:
                        raise ValueError("empty image response")
                    encoded = self._normalize_base64_image(encoded)
                    # An HTTP 200 does not prove that the body contains an image.
                    with open_validated_image(decode_image_base64(encoded)):
                        pass
                    logger.info("image.edit.result_ready download_validate_ms=%d total_ms=%d",
                                int((time.perf_counter() - download_started) * 1000),
                                int((time.perf_counter() - start_ts) * 1000))
                    self._emit_progress(progress_callback, 96)
                    return RetouchResult(
                        image_base64=encoded, provider="seedream", model=self.model
                    )
                except httpx.HTTPStatusError as exc:
                    status = exc.response.status_code
                    # Only retry a different input representation after an explicit
                    # validation rejection. Never duplicate a paid call on timeout.
                    upstream_code, upstream_id, upstream_message = upstream_problem(exc.response)
                    logger.warning("image.edit.rejected status=%d code=%s upstream_req=%s reason=%s images=%d",
                                   status, upstream_code, upstream_id, upstream_message,
                                   len(reference_images) if reference_images else 1)
                    code, description, retryable = rejection(status,upstream_code,upstream_message)
                    if accepted:
                        code, description, retryable = "image_outcome_unknown", "生成响应已收到，但结果下载失败，需核查后再处理", False
                    reference = f"；错误码 {upstream_code}" if upstream_code!='unknown' else ""
                    if upstream_id: reference += f"；请求编号 {upstream_id}"
                    raise ImageGenerationError(f"{description}（HTTP {status}{reference}）",
                                               code=code, retryable=retryable) from exc
                except httpx.TimeoutException as exc:
                    raise ImageGenerationError(
                        "图片生成请求超时",
                        code="image_outcome_unknown",
                        retryable=False,
                    ) from exc
                except httpx.TransportError as exc:
                    raise ImageGenerationError(
                        "图片生成服务暂不可达",
                        code="image_outcome_unknown",
                        retryable=False,
                    ) from exc
                except ImageGenerationError:
                    raise
                except (ValueError, TypeError, HTTPException) as exc:
                    raise ImageGenerationError(
                        "图片生成服务未返回有效图片",
                        code="image_invalid_response",
                        retryable=False,
                    ) from exc
        raise ImageGenerationError("图片生成失败")

    def _prepare_image_for_upload(
        self, image_base64: str, image_bytes: bytes | None = None
    ) -> tuple[str, dict[str, Any]]:
        raw = (
            image_bytes
            if image_bytes is not None
            else decode_image_base64(image_base64)
        )
        try:
            with open_validated_image(raw) as image:
                source_size = image.size
                # Already-normalized JPEGs from the job submission do not need recompression.
                if image.format == "JPEG" and image.mode == "RGB" and image.getexif().get(274, 1) == 1 and max(image.size) <= self.max_input_side:
                    return base64.b64encode(raw).decode("ascii"), {
                        "resized": False, "source_size": source_size,
                        "source_orientation": self._orientation_by_size(source_size),
                    }
                display_image = ImageOps.exif_transpose(image)
                rgb = display_image.convert("RGB")
                source_size = rgb.size
                source_orientation = self._orientation_by_size(source_size)
                resized = False
                if max(rgb.size) > self.max_input_side:
                    rgb.thumbnail(
                        (self.max_input_side, self.max_input_side),
                        Image.Resampling.LANCZOS,
                    )
                    resized = True
                out = io.BytesIO()
                rgb.save(out, format="JPEG", quality=self.jpeg_quality, optimize=True)
                return (
                    base64.b64encode(out.getvalue()).decode("utf-8"),
                    {
                        "resized": resized,
                        "source_size": source_size,
                        "source_orientation": source_orientation,
                    },
                )
        except HTTPException:
            raise
        except Exception as exc:
            raise RuntimeError("invalid image bytes") from exc

    def _orientation_by_size(self, size: tuple[int, int]) -> str:
        width, height = size
        if width == height:
            return "square"
        return "landscape" if width > height else "portrait"



    def _normalize_base64_image(self, image_base64: str) -> str:
        text = image_base64.strip()
        if text.startswith("data:image") and "," in text:
            _, payload = text.split(",", 1)
            return payload.strip()
        return text

    def _normalize_preset(self, preset: str) -> str:
        value = (preset or "").strip().lower()
        mapping = {
            "bg_cleanup": "bg_cleanup",
            "portrait_beauty": "portrait_beauty",
            "color_grade": "color_grade",
            "natural": "portrait_beauty",
            "portrait": "portrait_beauty",
            "food": "color_grade",
            "night": "color_grade",
            "cinematic": "color_grade",
        }
        return mapping.get(value, "portrait_beauty")

    def _build_prompt(self, preset: str, strength: float, scene_hint: str | None,
                      custom_prompt: str | None) -> str:
        return build_retouch_prompt(self._normalize_preset(preset), strength,
                                    scene_hint or "general", custom_prompt or "")

    async def _extract_image_base64(
        self,
        client: httpx.AsyncClient,
        response_data: dict[str, Any],
        progress_callback: Callable[[int], None] | None = None,
    ) -> str | None:
        direct_b64 = response_data.get("b64_json")
        if isinstance(direct_b64, str) and direct_b64.strip():
            self._emit_progress(progress_callback, 90)
            return direct_b64.strip()
        direct_url = response_data.get("url")
        if isinstance(direct_url, str) and direct_url.strip():
            self._emit_progress(progress_callback, 84)
            return await self._download_as_base64(
                client,
                direct_url.strip(),
                progress_callback=progress_callback,
            )

        data_items = response_data.get("data")
        if isinstance(data_items, list):
            for item in data_items:
                if not isinstance(item, dict):
                    continue
                b64 = item.get("b64_json")
                if isinstance(b64, str) and b64.strip():
                    self._emit_progress(progress_callback, 90)
                    return b64.strip()
                url = item.get("url")
                if isinstance(url, str) and url.strip():
                    self._emit_progress(progress_callback, 84)
                    return await self._download_as_base64(
                        client,
                        url.strip(),
                        progress_callback=progress_callback,
                    )

        for _, value in response_data.items():
            if isinstance(value, dict):
                nested_b64 = value.get("b64_json")
                if isinstance(nested_b64, str) and nested_b64.strip():
                    self._emit_progress(progress_callback, 90)
                    return nested_b64.strip()
                nested_url = value.get("url")
                if isinstance(nested_url, str) and nested_url.strip():
                    self._emit_progress(progress_callback, 84)
                    return await self._download_as_base64(
                        client,
                        nested_url.strip(),
                        progress_callback=progress_callback,
                    )
            if isinstance(value, list):
                for item in value:
                    if not isinstance(item, dict):
                        continue
                    nested_b64 = item.get("b64_json")
                    if isinstance(nested_b64, str) and nested_b64.strip():
                        self._emit_progress(progress_callback, 90)
                        return nested_b64.strip()
                    nested_url = item.get("url")
                    if isinstance(nested_url, str) and nested_url.strip():
                        self._emit_progress(progress_callback, 84)
                        return await self._download_as_base64(
                            client,
                            nested_url.strip(),
                            progress_callback=progress_callback,
                        )

        return None

    async def _download_as_base64(
        self,
        client: httpx.AsyncClient,
        url: str,
        progress_callback: Callable[[int], None] | None = None,
    ) -> str:
        parsed = urlparse(url)
        logger.info(
            "retouch.provider.download.start host=%s path=%s",
            parsed.netloc or "-",
            parsed.path[:120] or "/",
        )
        self._emit_progress(progress_callback, 86)
        resp = await client.get(url, timeout=httpx.Timeout(20.0,connect=8.0,write=10.0,pool=5.0))
        upstream_req = self._extract_upstream_request_id(resp)
        logger.info(
            "retouch.provider.download.http status=%d upstream_req=%s",
            resp.status_code,
            upstream_req,
        )
        resp.raise_for_status()
        encoded = base64.b64encode(resp.content).decode("utf-8")
        logger.info(
            "retouch.provider.download.success upstream_req=%s bytes=%d",
            upstream_req,
            len(resp.content),
        )
        self._emit_progress(progress_callback, 92)
        return encoded

    def _emit_progress(
        self, progress_callback: Callable[[int], None] | None, progress: int
    ) -> None:
        if progress_callback is None:
            return
        try:
            progress_callback(max(0, min(99, int(progress))))
        except Exception:
            logger.debug("retouch.provider.progress_callback failed", exc_info=True)

    def _extract_upstream_request_id(self, response: httpx.Response) -> str:
        for key in (
            "x-request-id",
            "x-tt-logid",
            "x-logid",
            "x-amzn-requestid",
            "trace-id",
        ):
            value = response.headers.get(key, "").strip()
            if value:
                return value
        return "-"

    def _cfg_raw(self, suffix: str) -> str | None:
        key = f"{self.config_prefix}_{suffix}"
        raw = os.getenv(key)
        if raw is not None and raw.strip():
            return raw.strip()
        if self.fallback_prefix:
            fallback_key = f"{self.fallback_prefix}_{suffix}"
            fallback_raw = os.getenv(fallback_key)
            if fallback_raw is not None and fallback_raw.strip():
                return fallback_raw.strip()
        return None

    def _cfg_str(self, suffix: str, default: str) -> str:
        raw = self._cfg_raw(suffix)
        if raw is None:
            return default
        return raw.strip() or default

    def _env_choice(self, suffix: str, default: str, allowed: set[str]) -> str:
        raw = self._cfg_raw(suffix)
        if raw is None:
            return default
        value = raw.lower()
        if value in allowed:
            return value
        return default

    def _env_bool(self, suffix: str, default: bool) -> bool:
        raw = self._cfg_raw(suffix)
        if raw is None:
            return default
        return raw.lower() in {"1", "true", "yes", "on"}

    def _env_int(
        self, suffix: str, default: int, min_value: int, max_value: int
    ) -> int:
        raw = self._cfg_raw(suffix)
        if raw is None:
            return default
        try:
            value = int(raw)
        except Exception:
            return default
        return max(min_value, min(max_value, value))

    def _env_float(
        self, suffix: str, default: float, min_value: float, max_value: float
    ) -> float:
        raw = self._cfg_raw(suffix)
        if raw is None:
            return default
        try:
            value = float(raw)
        except Exception:
            return default
        return max(min_value, min(max_value, value))
