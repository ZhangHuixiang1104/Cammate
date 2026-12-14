"""社区图片输入、上传路径和参考图片读取。"""

from __future__ import annotations

import io
import time
import uuid
from pathlib import Path

from fastapi import HTTPException
from PIL import Image, ImageOps

from app.core.config import PROJECT_ROOT, SETTINGS
from app.core.database import open_db
from app.services.image_validation import decode_image_base64, open_validated_image

from .common import (
    _normalize_place_tag,
    _normalize_scene_type,
)


def _prepare_jpeg_bytes(image_base64: str, max_side: int) -> bytes:
    raw = decode_image_base64(image_base64)
    try:
        with open_validated_image(raw) as image:
            if image.format == "JPEG" and image.mode == "RGB" and image.getexif().get(274, 1) == 1 and max(image.size) <= max_side:
                return raw
            display = ImageOps.exif_transpose(image).convert("RGB")
            if max(display.size) > max_side:
                display.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            display.save(out, format="JPEG", quality=92, optimize=True)
            data = out.getvalue()
            if not data:
                raise HTTPException(status_code=400, detail="empty normalized image")
            return data
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail="invalid image bytes") from exc


def _save_upload_image(image_bytes: bytes) -> Path:
    upload_dir = SETTINGS.community_upload_dir
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_name = f"post_{int(time.time())}_{uuid.uuid4().hex[:10]}.jpg"
    path = (upload_dir / file_name).resolve()
    base_dir = upload_dir.resolve()
    # 不使用字符串前缀判断，避免 /a/b 与 /a/bad 这类前缀误判。
    if base_dir not in path.parents:
        raise HTTPException(status_code=500, detail="invalid upload path")
    path.write_bytes(image_bytes)
    return path


def _resolve_community_image_path(raw_path: str) -> Path:
    raw = str(raw_path or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="invalid image path")

    path = Path(raw)
    resolved = path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve()
    allowed_roots = [
        SETTINGS.community_upload_dir.resolve(),
        SETTINGS.community_demo_asset_dir.resolve(),
    ]
    if all(root not in resolved.parents for root in allowed_roots):
        raise HTTPException(status_code=400, detail="invalid image path")
    return resolved


def _delete_uploaded_community_image(raw_path: str) -> bool:
    raw = str(raw_path or "").strip()
    if not raw:
        return True
    try:
        resolved = _resolve_community_image_path(raw)
    except HTTPException:
        return False

    upload_root = SETTINGS.community_upload_dir.resolve()
    if upload_root not in resolved.parents:
        return False
    if not resolved.exists():
        return True
    try:
        resolved.unlink()
    except Exception:
        return False
    return True


def _load_reference_image_meta(reference_post_id: int) -> tuple[Path, str, str]:
    conn = open_db()
    try:
        row = conn.execute(
            """
            SELECT id, scene_type, place_tag, image_path, moderation_status
            FROM community_posts
            WHERE id = ?
            """,
            (reference_post_id,),
        ).fetchone()
    finally:
        conn.close()

    if row is not None and row["moderation_status"] == "deleted":
        raise HTTPException(
            status_code=404,
            detail="reference post deleted; select another reference image",
        )
    if row is None or row["moderation_status"] != "published":
        raise HTTPException(status_code=404, detail="reference post not found")

    reference_path = _resolve_community_image_path(str(row["image_path"] or ""))
    if not reference_path.exists():
        raise HTTPException(status_code=404, detail="reference image not found")

    scene = _normalize_scene_type(str(row["scene_type"] or "general"))
    place = _normalize_place_tag(str(row["place_tag"] or ""))
    return reference_path, scene, place
