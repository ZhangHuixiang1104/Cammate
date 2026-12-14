"""Owner-checked original/preview/thumbnail routes; originals remain unchanged."""

import base64
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
import time
from fastapi import HTTPException
from app.core.database import open_db
from app.core.config import SETTINGS
from app.services.image_variants import preview_webp
from .job_policy import _CREATIVE_RESULT_TTL_SEC
from .job_results import _load_stored_image_base64
from .resources import _OBJECT_STORAGE
from .creation_assets import asset_row

_LOCKS = tuple(Lock() for _ in range(64))


def read(user_id, job_id, variant="original", role="result"):
    sizes = {"thumb": 320, "preview": 960}
    if variant not in {"original", *sizes}:
        raise HTTPException(422, "unsupported image variant")
    with closing(open_db()) as conn:
        row = conn.execute(
            "SELECT * FROM community_creative_jobs WHERE id=? AND user_id=? AND NOT EXISTS(SELECT 1 FROM creative_job_deletions d WHERE d.job_id=community_creative_jobs.id)",
            (job_id, user_id),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "creation not found")
    if role == "result":
        if row["job_type"] not in {"compose", "cocreate"}:
            raise HTTPException(404, "this is a text record, not an image")
        if row["status"] != "success":
            raise HTTPException(409, "creation is not complete")
        if (
            row["error_code"] == "result_expired"
            or (row["finished_at"] or row["updated_at"]) + _CREATIVE_RESULT_TTL_SEC <= time.time()
        ):
            raise HTTPException(410, "creation image expired")
        identity = (
            row["sha256"],
            row["result_storage_key"],
            row["result_image_path"],
            row["updated_at"],
        )

        def load():
            value = row["result_image_base64"]
            if not value and row["result_storage_key"]:
                value = _OBJECT_STORAGE.load_base64(
                    row["result_storage_provider"], row["result_storage_key"]
                )
            if not value and row["result_image_path"]:
                value = _load_stored_image_base64(row["result_image_path"])
            if not value:
                raise HTTPException(404, "creation image file is unavailable")
            return base64.b64decode(value, validate=True)

    else:
        asset = asset_row(user_id, job_id, role)
        identity = (asset["sha256"], asset["storage_key"])

        def load():
            value = _OBJECT_STORAGE.load_base64(asset["storage_provider"], asset["storage_key"])
            if not value:
                raise HTTPException(404, "input snapshot file is unavailable")
            return base64.b64decode(value, validate=True)

    # Authorization and retention checks happen before any cached bytes/304 can be returned.
    if variant == "original":
        body = load()
        mime = (
            "image/png"
            if body.startswith(b"\x89PNG")
            else "image/webp" if body[:4] == b"RIFF" else "image/jpeg"
        )
    else:
        directory = SETTINGS.community_creative_result_dir / ".previews"
        directory.mkdir(parents=True, exist_ok=True)
        key = sha256(
            repr((user_id, job_id, role, variant, identity, "webp-v1")).encode()
        ).hexdigest()
        target = directory / (key + ".webp")
        with _LOCKS[job_id % len(_LOCKS)]:
            if not target.exists():
                body = preview_webp(load(), sizes[variant])
                temporary = None
                try:
                    with NamedTemporaryFile(dir=directory, suffix=".tmp", delete=False) as out:
                        temporary = Path(out.name)
                        out.write(body)
                    temporary.replace(target)
                finally:
                    if temporary:
                        temporary.unlink(missing_ok=True)
            body = target.read_bytes()
        mime = "image/webp"
    return body, mime, '"' + sha256(body).hexdigest() + '"'


def cleanup_previews():
    directory = SETTINGS.community_creative_result_dir / ".previews"
    if not directory.exists():
        return
    cutoff = time.time() - min(_CREATIVE_RESULT_TTL_SEC, 86400)
    for path in directory.glob("*.webp"):
        if path.stat().st_mtime < cutoff:
            path.unlink(missing_ok=True)
