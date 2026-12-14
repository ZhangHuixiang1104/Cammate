"""Private, job-owned input snapshots. No community post is created for an upload."""

from contextlib import closing
import time
import uuid
from fastapi import HTTPException
from app.core.database import open_db
from .resources import _OBJECT_STORAGE
from .job_policy import _CREATIVE_RESULT_TTL_SEC
from .generation_recovery import _owned


def ensure_schema(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS creative_job_assets(
        job_id INTEGER NOT NULL REFERENCES community_creative_jobs(id) ON DELETE CASCADE,
        role TEXT NOT NULL CHECK(role IN ('person','person_a','person_b','scene')),
        storage_provider TEXT NOT NULL, storage_key TEXT NOT NULL, mime_type TEXT NOT NULL,
        sha256 TEXT NOT NULL, expires_at INTEGER NOT NULL, PRIMARY KEY(job_id,role))"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_creative_assets_expiry ON creative_job_assets(expires_at)"
    )


def capture(job_id, token, scene, people):
    if job_id is None:
        return
    roles = ["person"] if len(people) == 1 else ["person_a", "person_b"]
    with closing(open_db()) as conn:
        _owned(conn, job_id, token)
        present = {
            row["role"]
            for row in conn.execute(
                "SELECT role FROM creative_job_assets WHERE job_id=?", (job_id,)
            )
        }
    for role, encoded in [("scene", scene), *zip(roles, people)]:
        if role in present:
            continue
        stored = _OBJECT_STORAGE.store_image(
            job_id, "input_" + role + "_" + uuid.uuid4().hex, encoded
        )
        if stored is None:
            raise RuntimeError("private input snapshot could not be stored")
        committed = False
        try:
            with closing(open_db()) as conn, conn:
                conn.execute("BEGIN IMMEDIATE")
                _owned(conn, job_id, token)
                committed = (
                    conn.execute(
                        """INSERT OR IGNORE INTO creative_job_assets
                    (job_id,role,storage_provider,storage_key,mime_type,sha256,expires_at)
                    VALUES(?,?,?,?,?,?,?)""",
                        (
                            job_id,
                            role,
                            stored.provider,
                            stored.storage_key,
                            stored.mime_type,
                            stored.sha256,
                            int(time.time()) + _CREATIVE_RESULT_TTL_SEC,
                        ),
                    ).rowcount
                    == 1
                )
        finally:
            if not committed:
                _OBJECT_STORAGE.delete_object(stored.provider, stored.storage_key)


def asset_row(user_id, job_id, role):
    if role not in {"scene", "person", "person_a", "person_b"}:
        raise HTTPException(422, "unsupported input role")
    with closing(open_db()) as conn:
        job = conn.execute(
            "SELECT id FROM community_creative_jobs WHERE id=? AND user_id=? AND NOT EXISTS(SELECT 1 FROM creative_job_deletions d WHERE d.job_id=community_creative_jobs.id)",
            (job_id, user_id),
        ).fetchone()
        if job is None:
            raise HTTPException(404, "creation not found")
        row = conn.execute(
            "SELECT * FROM creative_job_assets WHERE job_id=? AND role=?", (job_id, role)
        ).fetchone()
    if row is None:
        raise HTTPException(404, "input snapshot was not retained for this record")
    if row["expires_at"] <= time.time():
        raise HTTPException(410, "input snapshot expired")
    return row


def cleanup_expired(batch=100):
    with closing(open_db()) as conn, conn:
        # Serialize against manual retries so a newly claimed task keeps its inputs.
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            """SELECT a.* FROM creative_job_assets a JOIN community_creative_jobs j ON j.id=a.job_id
            WHERE a.expires_at<=? AND j.status NOT IN ('running','queued') LIMIT ?""",
            (int(time.time()), max(1, min(batch, 1000))),
        ).fetchall()
        for row in rows:
            if _OBJECT_STORAGE.delete_object(row["storage_provider"], row["storage_key"]):
                conn.execute(
                    "DELETE FROM creative_job_assets WHERE job_id=? AND role=? AND storage_key=?",
                    (row["job_id"], row["role"], row["storage_key"]),
                )
