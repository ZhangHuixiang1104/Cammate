"""Owner-scoped, versioned photo facts with a short cross-worker reservation."""

import asyncio
from contextlib import closing
import hashlib
import json
import os
import time
import uuid

from starlette.concurrency import run_in_threadpool
from app.core.database import open_db

VERSION = "static-photo-v2"
TTL = 15 * 60
RESERVATION = 40


def cache_key(raw: bytes) -> str:
    contract = "|".join((VERSION, os.getenv("ARK_MODEL", ""),
                         os.getenv("ARK_CHAT_API_URL", ""), os.getenv("ARK_API_URL", "")))
    return hashlib.sha256(contract.encode() + b"\0" + raw).hexdigest()


def _claim(user_id, key, token):
    now = int(time.time())
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM photo_analysis_cache WHERE expires_at <= ?", (now,))
        row = conn.execute("SELECT * FROM photo_analysis_cache WHERE user_id=? AND cache_key=?",
                           (user_id, key)).fetchone()
        if row and row["result_json"]:
            return json.loads(row["result_json"])
        if row and row["reserved_until"] > now:
            return False
        # Bound retained analysis metadata per owner; no image bytes are stored here.
        conn.execute("""DELETE FROM photo_analysis_cache WHERE user_id=? AND cache_key IN
            (SELECT cache_key FROM photo_analysis_cache WHERE user_id=? AND result_json != ''
             ORDER BY expires_at DESC LIMIT -1 OFFSET 49)""", (user_id, user_id))
        conn.execute("""INSERT INTO photo_analysis_cache
            (user_id,cache_key,result_json,reservation,reserved_until,expires_at)
            VALUES (?,?,'',?,?,?) ON CONFLICT(user_id,cache_key) DO UPDATE SET
            reservation=excluded.reservation,reserved_until=excluded.reserved_until,
            expires_at=excluded.expires_at""", (user_id, key, token, now + RESERVATION, now + TTL))
        return True


def _finish(user_id, key, token, result):
    with closing(open_db()) as conn, conn:
        if result is None:
            conn.execute("DELETE FROM photo_analysis_cache WHERE user_id=? AND cache_key=? AND reservation=?",
                         (user_id, key, token))
        else:
            encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
            if len(encoded) > 16000:
                raise ValueError("photo analysis exceeds cache budget")
            conn.execute("""UPDATE photo_analysis_cache SET result_json=?,reservation='',reserved_until=0
                WHERE user_id=? AND cache_key=? AND reservation=?""", (encoded, user_id, key, token))


async def get_or_analyze(user_id: int, raw: bytes, analyze):
    key, token = cache_key(raw), uuid.uuid4().hex
    while True:
        claimed = await run_in_threadpool(_claim, user_id, key, token)
        if isinstance(claimed, dict):
            return claimed
        if claimed is True:
            break
        await asyncio.sleep(.1)
    try:
        result = await analyze()
        if not isinstance(result, dict):
            raise ValueError("invalid photo analysis")
        await run_in_threadpool(_finish, user_id, key, token, result)
        return result
    except BaseException:
        await run_in_threadpool(_finish, user_id, key, token, None)
        raise
