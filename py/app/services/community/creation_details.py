"""作品元数据查询不加载图片正文；所有读取应用当前用户归属。"""

from contextlib import closing
import time
import json
from .job_policy import _CREATIVE_RESULT_TTL_SEC
from fastapi import HTTPException
from app.core.database import open_db
from .creation_info import title, result_kind, media_status
from providers.image_diagnostics import public_failure


def read_creation(user_id: int, job_id: int) -> dict:
    with closing(open_db()) as conn:
        row = conn.execute(
            """SELECT id,job_type,status,progress,error_code,error_message,
            created_at,finished_at,updated_at,implementation_status,reference_post_id,agent_run_id,
            result_storage_key,result_image_path,result_meta,
            (result_image_base64 IS NOT NULL AND result_image_base64<>'') AS legacy_result,
            (request_payload NOT IN ('','{}')) AS has_request FROM community_creative_jobs WHERE id=? AND user_id=? AND NOT EXISTS(SELECT 1 FROM creative_job_deletions d WHERE d.job_id=community_creative_jobs.id)""",
            (job_id, user_id),
        ).fetchone()
        assets = (
            {
                asset["role"]
                for asset in conn.execute(
                    "SELECT role FROM creative_job_assets WHERE job_id=? AND expires_at>?",
                    (job_id, int(time.time())),
                )
            }
            if row
            else set()
        )
    if row is None:
        raise HTTPException(404, "创作记录不存在或无权查看")
    status = media_status(row)
    available = status == "available"
    error_code, error_message = public_failure(row["error_code"], row["error_message"] or "")
    text_result = []
    if result_kind(row["job_type"]) == "text":
        try:
            meta = json.loads(row["result_meta"] or "{}")
            for key, label in (
                ("pose_hint", "动作"),
                ("framing_hint", "取景"),
                ("timing_hint", "时机"),
            ):
                if isinstance(meta.get(key), str) and meta[key].strip():
                    text_result.append(label + "：" + meta[key][:800])
            text_result.extend(
                str(value)[:400]
                for value in meta.get("alignment_checks", [])[:8]
                if isinstance(value, str)
            )
        except (ValueError, TypeError, AttributeError):
            pass
    retryable = (
        row["status"] == "failed"
        and row["error_code"]
        not in {
            "image_outcome_unknown",
            "result_expired",
            "image_request_invalid",
            "image_provider_http",
            "image_authentication",
            "image_configuration",
            "request_invalid",
            "image_output_policy",
            "image_input_policy",
        }
        and bool(row["has_request"])
        and time.time() - row["created_at"] < _CREATIVE_RESULT_TTL_SEC
    )
    return {
        "job_id": row["id"],
        "title": title(row["job_type"]),
        "job_type": row["job_type"],
        "result_kind": result_kind(row["job_type"]),
        "media_status": status,
        "text_result": text_result,
        "status": row["status"],
        "progress": row["progress"],
        "error_code": error_code,
        "error_message": error_message,
        "created_at": row["created_at"],
        "implementation_status": row["implementation_status"],
        "result_url": f"/agent/jobs/{job_id}/image" if available else None,
        "preview_url": f"/agent/jobs/{job_id}/image?variant=preview" if available else None,
        "input_previews": {
            role: f"/agent/jobs/{job_id}/inputs/{role}?variant=preview" for role in sorted(assets)
        },
        "can_retry": retryable,
        "can_cancel": row["status"] in ("queued", "running"),
        "reference_url": (
            f"/agent/jobs/{job_id}/inputs/scene?variant=preview"
            if "scene" in assets
            else (
                f"/community/posts/{row['reference_post_id']}/image?variant=thumb_640"
                if row["reference_post_id"]
                else None
            )
        ),
    }
