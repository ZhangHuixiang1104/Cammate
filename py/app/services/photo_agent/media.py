"""Owner-checked conversation previews and finished creation downloads."""
import base64
from contextlib import closing
import time

from fastapi import HTTPException
from app.core.database import open_db
from app.services.image_variants import preview_webp


def conversation_preview(user_id: int, conversation_id: str) -> bytes:
    with closing(open_db()) as conn:
        row = conn.execute(
            """SELECT image_base64 FROM photo_agent_conversations WHERE id=? AND user_id=?
               AND image_base64<>'' AND image_expires_at>?""",
            (conversation_id, user_id, int(time.time()))).fetchone()
    if not row:
        raise HTTPException(404, 'conversation photo expired or unavailable')
    return preview_webp(base64.b64decode(row['image_base64'], validate=True), 640)


def result_download(user_id: int, job_id: int) -> tuple[bytes, str, str]:
    from app.services.community.jobs import get_creative_job
    result = get_creative_job(user_id, job_id)
    if result.status != 'success' or not result.composed_image_base64:
        raise HTTPException(404, 'creative result is not available')
    data = base64.b64decode(result.composed_image_base64, validate=True)
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return data, 'image/png', 'png'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return data, 'image/webp', 'webp'
    return data, 'image/jpeg', 'jpg'
