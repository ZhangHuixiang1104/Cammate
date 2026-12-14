"""每轮独立的私有预览；原图分析有效期与聊天预览保留期分离。"""

import base64
from contextlib import closing
import hashlib
import io
import time

from fastapi import HTTPException
from PIL import Image, ImageOps
from app.core.database import open_db

PREVIEW_SECONDS = 7 * 86400
MAX_PER_USER = 100


def prepare(value: str | None):
    if not value:
        return None
    raw = base64.b64decode(value.split(",")[-1], validate=True)
    with Image.open(io.BytesIO(raw)) as image:
        photo = ImageOps.exif_transpose(image).convert("RGB")
        photo.thumbnail((960, 960))
        output = io.BytesIO()
        photo.save(output, "WEBP", quality=72, method=2)
        return output.getvalue(), hashlib.sha256(raw).hexdigest()


def insert(conn, user_id, run_id, preview, now):
    if preview is None:
        return
    conn.execute("DELETE FROM photo_agent_attachments WHERE expires_at<=?", (now,))
    conn.execute("""INSERT INTO photo_agent_attachments(run_id,user_id,preview,sha256,expires_at,created_at)
                    VALUES (?,?,?,?,?,?)""", (run_id, user_id, preview[0], preview[1], now + PREVIEW_SECONDS, now))
    conn.execute("""DELETE FROM photo_agent_attachments WHERE user_id=? AND run_id IN
        (SELECT run_id FROM photo_agent_attachments WHERE user_id=? ORDER BY created_at DESC,rowid DESC LIMIT -1 OFFSET ?)""",
        (user_id, user_id, MAX_PER_USER))


def read(user_id, run_id):
    with closing(open_db()) as conn:
        row = conn.execute("""SELECT a.preview FROM photo_agent_attachments a
            JOIN photo_agent_runs r ON r.id=a.run_id
            WHERE a.run_id=? AND a.user_id=? AND r.user_id=? AND a.expires_at>?""",
            (run_id, user_id, user_id, int(time.time()))).fetchone()
    if row is None:
        raise HTTPException(404, "照片预览已过期或不可用")
    return bytes(row[0])
