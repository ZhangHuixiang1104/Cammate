"""Paid generation checkpoints. An ambiguous external outcome is never resubmitted.

The small ledger lives in SQLite, image payloads in atomic shared-volume files.
A crash between the provider response and the checkpoint remains ambiguous; without
provider-side idempotency/query support we deliberately stop, rather than pay again.
"""

from contextlib import closing
import json
import os
from pathlib import Path
import time
import uuid

from app.core.database import open_db
from app.core.config import SETTINGS
from providers.image_errors import ImageGenerationError
from .job_policy import _CreativeJobLeaseLostError


def _path(job_id: int, operation_id: str) -> Path:
    if not operation_id.isalnum():
        raise ValueError("invalid generation operation")
    return SETTINGS.community_creative_result_dir / ".generation" / f"{int(job_id)}-{operation_id}.json"


def _owned(conn, job_id, token):
    row = conn.execute("""SELECT id FROM community_creative_jobs WHERE id=? AND status='running'
        AND attempt_token=? AND cancel_requested=0 AND (attempt_token='' OR lease_expires_at>?)""",
        (job_id, token, int(time.time()))).fetchone()
    if row is None:
        raise _CreativeJobLeaseLostError("generation lease lost")


def _read_result(job_id, operation_id):
    try:
        envelope = json.loads(_path(job_id, operation_id).read_text(encoding="utf-8"))
        if envelope["operation_id"] == operation_id and isinstance(envelope["result"], dict):
            return envelope["result"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def restore(job_id: int, token: str) -> dict | None:
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        _owned(conn, job_id, token)
        row = conn.execute("SELECT * FROM creative_generation_operations WHERE job_id=?", (job_id,)).fetchone()
        if row is None:
            conn.execute("""INSERT INTO creative_generation_operations
                (job_id,operation_id,phase,updated_at) VALUES (?,?,'prepared',?)""",
                (job_id, uuid.uuid4().hex, int(time.time())))
            return None
        result = _read_result(job_id, row["operation_id"])
        if result is not None:
            conn.execute("UPDATE creative_generation_operations SET phase='generated',updated_at=? WHERE job_id=?",
                         (int(time.time()), job_id))
            return result
        if row["phase"] != "prepared":
            raise ImageGenerationError("云端生成结果待核查，已暂停重复提交，请联系管理员",
                                       code="image_outcome_unknown", retryable=False)
        return None


def dispatched(job_id: int | None, token: str):
    if job_id is None:
        return
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        _owned(conn, job_id, token)
        changed = conn.execute("""UPDATE creative_generation_operations SET phase='dispatched',updated_at=?
            WHERE job_id=? AND phase='prepared'""", (int(time.time()), job_id)).rowcount
        if changed != 1:
            raise ImageGenerationError("生成请求状态待核查，未重复提交", code="image_outcome_unknown", retryable=False)


def checkpoint(job_id: int, token: str, result: dict):
    with closing(open_db()) as conn:
        _owned(conn, job_id, token)
        row = conn.execute("SELECT operation_id FROM creative_generation_operations WHERE job_id=?", (job_id,)).fetchone()
    path = _path(job_id, row["operation_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump({"operation_id": row["operation_id"], "result": result}, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        with closing(open_db()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            _owned(conn, job_id, token)
            os.replace(temporary, path)
            conn.execute("UPDATE creative_generation_operations SET phase='generated',updated_at=? WHERE job_id=?",
                         (int(time.time()), job_id))
    finally:
        temporary.unlink(missing_ok=True)


def failure_policy(job_id: int, token: str, retryable: bool, code: str) -> tuple[bool, str]:
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        _owned(conn, job_id, token)
        row = conn.execute("SELECT * FROM creative_generation_operations WHERE job_id=?", (job_id,)).fetchone()
        if row and _read_result(job_id, row["operation_id"]) is not None:
            return True, "result_persistence_failed"
        if row is None or row["phase"] == "prepared":
            return retryable, code
        if row["phase"] == "generated":
            conn.execute("UPDATE creative_generation_operations SET phase='unknown',updated_at=? WHERE job_id=?",
                         (int(time.time()), job_id))
            return False, "image_outcome_unknown"
        if code in {"image_rate_limited", "image_authentication", "image_provider_http", "image_request_invalid", "image_output_policy", "image_input_policy"}:
            conn.execute("UPDATE creative_generation_operations SET phase='prepared',updated_at=? WHERE job_id=?",
                         (int(time.time()), job_id))
            return retryable, code
        conn.execute("UPDATE creative_generation_operations SET phase='unknown',updated_at=? WHERE job_id=?",
                     (int(time.time()), job_id))
        return False, "image_outcome_unknown"


def require_retry_safe(conn, job_id: int):
    row = conn.execute("SELECT phase FROM creative_generation_operations WHERE job_id=?", (job_id,)).fetchone()
    if row and row["phase"] in {"dispatched", "unknown", "expired"}:
        from fastapi import HTTPException
        raise HTTPException(409, "image_outcome_unknown: 云端结果待核查，不能直接重新提交生成")


def cleanup(conn, job_id: int):
    row = conn.execute("SELECT operation_id FROM creative_generation_operations WHERE job_id=?", (job_id,)).fetchone()
    if row:
        _path(job_id, row["operation_id"]).unlink(missing_ok=True)
        conn.execute("UPDATE creative_generation_operations SET phase='expired' WHERE job_id=?", (job_id,))
