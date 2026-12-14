"""Private reference uploads and derived previews; no community publication required."""

import base64, hashlib, time, uuid
from contextlib import closing
from tempfile import NamedTemporaryFile
from threading import Lock, BoundedSemaphore
from pathlib import Path
from fastapi import HTTPException
from app.core.database import open_db
from app.services.community.resources import _OBJECT_STORAGE
from app.services.image_validation import validate_image_base64
from app.services.image_variants import preview_webp
from .store import owned
from app.core.config import SETTINGS

_PREVIEW_LOCKS = tuple(Lock() for _ in range(32))
_PREVIEW_ENCODERS = BoundedSemaphore(2)


def upload(user_id, request):
    if request.image_base64:
        raw = validate_image_base64(request.image_base64)
    else:
        from app.services.community.post_media import read_post_image

        raw = read_post_image(request.post_id, "original").body
    from app.services.community.media import _prepare_jpeg_bytes

    raw = _prepare_jpeg_bytes(base64.b64encode(raw).decode(), 1920)
    digest = hashlib.sha256(raw).hexdigest()
    fingerprint = hashlib.sha256(
        (digest + "|" + request.title + "|" + str(request.post_id)).encode()
    ).hexdigest()
    with closing(open_db()) as conn:
        existing = conn.execute(
            "SELECT id,input_hash,deleted_at FROM photo_references WHERE user_id=? AND request_id=?",
            (user_id, request.request_id),
        ).fetchone()
        if existing:
            if existing["input_hash"] != fingerprint:
                raise HTTPException(409, "请求编号已用于另一张参考")
            if existing["deleted_at"]:
                raise HTTPException(410, "该参考已删除，请重新选择图片")
            return {"id": existing["id"]}
        if (
            conn.execute(
                "SELECT COUNT(*) FROM photo_references WHERE user_id=? AND deleted_at IS NULL",
                (user_id,),
            ).fetchone()[0]
            >= 500
        ):
            raise HTTPException(409, "参考收藏已满，请先清理一些记录")
    stored = _OBJECT_STORAGE.store_image(
        0, "reference_" + uuid.uuid4().hex, base64.b64encode(raw).decode()
    )
    committed = False
    try:
        with closing(open_db()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                """INSERT OR IGNORE INTO photo_references
                (user_id,source_post_id,title,storage_provider,storage_key,sha256,request_id,input_hash,created_at)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (
                    user_id,
                    request.post_id,
                    request.title,
                    stored.provider,
                    stored.storage_key,
                    digest,
                    request.request_id,
                    fingerprint,
                    int(time.time()),
                ),
            )
            inserted = cur.rowcount == 1
            row = conn.execute(
                "SELECT id,input_hash,deleted_at FROM photo_references WHERE user_id=? AND request_id=?",
                (user_id, request.request_id),
            ).fetchone()
            if row["input_hash"] != fingerprint:
                raise HTTPException(409, "请求编号冲突")
            if row["deleted_at"]:
                raise HTTPException(410, "该参考已删除")
        committed = inserted
        return {"id": row["id"]}
    finally:
        if not committed:
            _OBJECT_STORAGE.delete_object(stored.provider, stored.storage_key)


def read(user_id, reference_id, variant="preview"):
    if variant not in {"original", "preview", "thumb"}:
        raise HTTPException(422, "无效图片尺寸")
    with closing(open_db()) as conn:
        row = owned(conn, user_id, reference_id)
    directory = SETTINGS.community_creative_result_dir / ".reference-previews"
    target = directory / f"{user_id}-{reference_id}-{row['sha256']}-{variant}.webp"
    if variant != "original":
        with _PREVIEW_LOCKS[reference_id % len(_PREVIEW_LOCKS)]:
            with closing(open_db()) as conn:
                owned(conn, user_id, reference_id)
            if target.exists():
                try:
                    return target.read_bytes(), "image/webp"
                except FileNotFoundError:
                    pass
            raw = _original(row)
            with _PREVIEW_ENCODERS:
                body = preview_webp(raw, 320 if variant == "thumb" else 960)
            directory.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with NamedTemporaryFile(dir=directory, suffix=".tmp", delete=False) as file:
                    temporary = Path(file.name)
                    file.write(body)
                temporary.replace(target)
            finally:
                if temporary:
                    temporary.unlink(missing_ok=True)
            return body, "image/webp"
    return _original(row), "image/jpeg"


def _original(row):
    value = _OBJECT_STORAGE.load_base64(row["storage_provider"], row["storage_key"])
    if not value:
        raise HTTPException(404, "参考图片暂不可用")
    raw = base64.b64decode(value, validate=True)
    return raw


def cleanup_deleted():
    with closing(open_db()) as conn:
        rows = conn.execute(
            "SELECT * FROM photo_references WHERE deleted_at IS NOT NULL AND purged_at IS NULL LIMIT 20"
        ).fetchall()
    for row in rows:
        with _PREVIEW_LOCKS[row["id"] % len(_PREVIEW_LOCKS)]:
            if _OBJECT_STORAGE.delete_object(row["storage_provider"], row["storage_key"]):
                directory = SETTINGS.community_creative_result_dir / ".reference-previews"
                for variant in ("thumb", "preview"):
                    (
                        directory / f"{row['user_id']}-{row['id']}-{row['sha256']}-{variant}.webp"
                    ).unlink(missing_ok=True)
                with closing(open_db()) as conn, conn:
                    conn.execute(
                        "UPDATE photo_references SET storage_key='',purged_at=? WHERE id=?",
                        (int(time.time()), row["id"]),
                    )
                    conn.execute(
                        "UPDATE reference_plan_versions SET analysis_json='{}',plans_json='[]' WHERE reference_id=?",
                        (row["id"],),
                    )
