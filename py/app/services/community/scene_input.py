"""Resolve uploaded/private scene inputs without publishing them as community posts."""
import base64

from app.core.config import SETTINGS
from app.models.schemas import CompositionSceneInput
from .common import _normalize_scene_type
from .media import _load_reference_image_meta, _prepare_jpeg_bytes


def scene_payload(req: CompositionSceneInput) -> dict:
    data = {"reference_post_id": req.reference_post_id,
            "scene_hint": req.scene_hint, "place_label": req.place_label}
    if req.reference_image_base64 is not None:
        data["reference_image_base64"] = base64.b64encode(_prepare_jpeg_bytes(
            req.reference_image_base64, SETTINGS.community_upload_max_side)).decode("ascii")
    return data


def resolve_scene(req: CompositionSceneInput) -> tuple[str, str, str]:
    if req.reference_image_base64 is not None:
        return req.reference_image_base64, _normalize_scene_type(req.scene_hint), req.place_label
    path, scene, place = _load_reference_image_meta(req.reference_post_id)
    return base64.b64encode(path.read_bytes()).decode("ascii"), scene, place
