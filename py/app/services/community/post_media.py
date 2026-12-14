"""Published post media, derived image variants and explicit view events.

Every read checks current visibility before serving a cache entry or a 304.
Original images remain intact for detail pages and model inputs.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
import time
from typing import Literal

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import SETTINGS
from app.core.database import open_db
from .media import _resolve_community_image_path
from app.services.image_variants import preview_webp

ImageVariant = Literal['original', 'thumb_320', 'thumb_640']
_SIDES = {'thumb_320': 320, 'thumb_640': 640}
_LOCKS = tuple(Lock() for _ in range(64))
_ENCODER_VERSION = 'webp-q78-v1'


@dataclass(frozen=True)
class PostImage:
    body: bytes
    media_type: str
    etag: str


def _original(post_id: int) -> tuple[bytes, str]:
    conn = open_db()
    try:
        row = conn.execute(
            """SELECT image_path, image_blob, image_mime_type FROM community_posts
               WHERE id=? AND moderation_status='published'""", (post_id,)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(404, 'community post not found')
    if row['image_blob']:
        return bytes(row['image_blob']), str(row['image_mime_type'] or 'image/jpeg')
    path = _resolve_community_image_path(str(row['image_path'] or ''))
    try:
        data = path.read_bytes()
    except FileNotFoundError as exc:
        raise HTTPException(404, 'image file not found') from exc
    media_type = {'png': 'image/png', 'webp': 'image/webp'}.get(path.suffix.lower()[1:], 'image/jpeg')
    return data, media_type


def read_post_image(post_id: int, variant: ImageVariant = 'original') -> PostImage:
    if variant not in {'original', *_SIDES}:
        raise HTTPException(422, 'unsupported image variant')
    source, media_type = _original(post_id)
    if variant == 'original':
        return PostImage(source, media_type, '"' + sha256(source).hexdigest() + '"')
    digest = sha256(source).hexdigest()
    directory = Path(os.getenv('COMMUNITY_IMAGE_CACHE_DIR',
                                str(SETTINGS.community_upload_dir.parent / 'image-variants')))
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f'{digest}-{variant}-{_ENCODER_VERSION}.webp'
    with _LOCKS[post_id % len(_LOCKS)]:
        if not target.is_file():
            try:
                encoded = preview_webp(source, _SIDES[variant])
                temporary = None
                try:
                    with NamedTemporaryFile(dir=directory, suffix='.tmp', delete=False) as output:
                        temporary = Path(output.name)
                        output.write(encoded)
                    temporary.replace(target)
                finally:
                    if temporary:
                        temporary.unlink(missing_ok=True)
            except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
                raise HTTPException(422, 'post image cannot be previewed') from exc
    body = target.read_bytes()
    return PostImage(body, 'image/webp', '"' + sha256(body).hexdigest() + '"')


def etag_matches(header: str | None, current: str) -> bool:
    if not header:
        return False
    return any(item.strip().removeprefix('W/') in {'*', current} for item in header.split(','))


def record_post_view(post_id: int, user_id: int) -> None:
    """A detail-page view, deduplicated for one user/post over 60 seconds."""
    now = int(time.time())
    conn = open_db()
    try:
        if not conn.execute("SELECT 1 FROM community_posts WHERE id=? AND moderation_status='published'",
                            (post_id,)).fetchone():
            raise HTTPException(404, 'community post not found')
        conn.execute(
            """INSERT INTO community_post_signals(post_id,user_id,signal_type,value,dwell_ms,created_at)
               SELECT ?,?,'open',1,0,? WHERE NOT EXISTS
               (SELECT 1 FROM community_post_signals WHERE post_id=? AND user_id=?
                AND signal_type='open' AND created_at>=?)""",
            (post_id, user_id, now, post_id, user_id, now - 60))
        conn.commit()
    finally:
        conn.close()
