"""Persistent user profile data; device preferences stay on the phone."""
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import HTTPException
from app.core.config import SETTINGS
from app.core.database import open_db
from app.models.schemas import UserView
from app.services.image_validation import validate_image_base64
from app.services.image_variants import preview_webp


def read_profile(user_id: int) -> UserView:
    conn = open_db()
    try:
        row = conn.execute('SELECT id,email,nickname,bio,avatar_path FROM users WHERE id=?', (user_id,)).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(404, 'user not found')
    version = Path(row['avatar_path']).stem if row['avatar_path'] else ''
    return UserView(id=row['id'], email=row['email'], nickname=row['nickname'], bio=row['bio'],
                    avatar_url=f'/auth/me/avatar?v={version}' if version else None)


def update_profile(user_id: int, nickname: str | None, bio: str | None) -> UserView:
    conn = open_db()
    try:
        conn.execute('UPDATE users SET nickname=COALESCE(?,nickname),bio=COALESCE(?,bio) WHERE id=?',
                     (nickname, bio, user_id))
        conn.commit()
    finally:
        conn.close()
    return read_profile(user_id)


def upload_avatar(user_id: int, encoded: str) -> UserView:
    content = preview_webp(validate_image_base64(encoded), 320)
    directory = SETTINGS.community_upload_dir.parent/'avatars'
    directory.mkdir(parents=True, exist_ok=True)
    path = directory/f'{user_id}-{sha256(content).hexdigest()}.webp'
    temporary = None
    try:
        with NamedTemporaryFile(dir=directory, delete=False, suffix='.tmp') as file:
            temporary = Path(file.name); file.write(content)
        temporary.replace(path)
    finally:
        if temporary: temporary.unlink(missing_ok=True)
    conn = open_db()
    try:
        conn.execute('UPDATE users SET avatar_path=? WHERE id=?', (path.name, user_id))
        conn.commit()
    finally:
        conn.close()
    return read_profile(user_id)


def read_avatar(user_id: int) -> bytes:
    conn = open_db()
    try:
        row = conn.execute('SELECT avatar_path FROM users WHERE id=?', (user_id,)).fetchone()
    finally:
        conn.close()
    if not row or not row['avatar_path']:
        raise HTTPException(404, 'avatar not found')
    directory = (SETTINGS.community_upload_dir.parent/'avatars').resolve()
    path = (directory/row['avatar_path']).resolve()
    if path.parent != directory or not path.name.startswith(f'{user_id}-'):
        raise HTTPException(404, 'avatar not found')
    try:
        return path.read_bytes()
    except FileNotFoundError as exc:
        raise HTTPException(404, 'avatar not found') from exc
