"""Private inputs and reviewable plans share the application's SQLite database."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any
from fastapi import HTTPException

from app.core.database import open_db
from app.models.photo_agent import AgentRunView, CreationPlan
from contextlib import closing

PLAN_TTL_SECONDS = 15 * 60


def create_run(user_id: int, goal: str, image_base64: str) -> str:
    now = int(time.time())
    run_id = uuid.uuid4().hex
    conn = open_db()
    try:
        from .config import AgentSettings

        settings = AgentSettings.from_env()
        conn.execute("BEGIN IMMEDIATE")
        total, owned = conn.execute(
            """SELECT COUNT(*),COALESCE(SUM(user_id=?),0) FROM photo_agent_runs
            WHERE status IN ('queued','running')""",
            (user_id,),
        ).fetchone()
        if total >= settings.max_pending or owned >= settings.max_user_pending:
            raise HTTPException(429, "agent queue is full; retry later")
        # Expired image inputs are cleared on subsequent agent activity. Metadata
        # remains available for the authenticated owner to inspect.
        conn.execute(
            "UPDATE photo_agent_runs SET image_base64 = '' WHERE expires_at <= ?",
            (now,),
        )
        conn.execute(
            """INSERT INTO photo_agent_runs
               (id, user_id, status, goal, image_base64, expires_at, created_at, updated_at)
               VALUES (?, ?, 'running', ?, ?, ?, ?, ?)""",
            (run_id, user_id, goal, image_base64, now + PLAN_TTL_SECONDS, now, now),
        )
        conn.commit()
        return run_id
    finally:
        conn.close()


def read_run(user_id: int, run_id: str) -> dict[str, Any]:
    conn = open_db()
    try:
        row = conn.execute(
            "SELECT * FROM photo_agent_runs WHERE id = ? AND user_id = ?",
            (run_id, user_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="agent run not found")
        data = dict(row)
        if data["expires_at"] <= int(time.time()) and data["image_base64"]:
            conn.execute(
                "UPDATE photo_agent_runs SET image_base64 = '' WHERE id = ?", (run_id,)
            )
            conn.commit()
            data["image_base64"] = ""
        return data
    finally:
        conn.close()


def update_run(
    user_id: int,
    run_id: str,
    *,
    status: str,
    message: str,
    steps: list[dict[str, Any]],
    plan: CreationPlan | None = None,
    error_code: str = "",
    reply: dict | None = None,
) -> None:
    conn = open_db()
    try:
        conn.execute(
            """UPDATE photo_agent_runs
               SET status = ?, message = ?, trace_json = ?, plan_json = ?,
                   error_code = ?, reply_json = ?, updated_at = ?,
                   image_base64 = CASE WHEN ? IN ('failed', 'completed') THEN '' ELSE image_base64 END
               WHERE id = ? AND user_id = ? AND status = 'running'""",
            (
                status,
                message[:2000],
                json.dumps(steps, ensure_ascii=False),
                plan.model_dump_json() if plan else None,
                error_code,
                json.dumps(reply or {}, ensure_ascii=False),
                int(time.time()),
                status,
                run_id,
                user_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def mark_submitted(user_id: int, run_id: str, job_id: int) -> None:
    conn = open_db()
    try:
        changed = conn.execute(
            """UPDATE photo_agent_runs SET status = 'submitted', confirmed_job_id = ?,
                   image_base64 = '', updated_at = ? WHERE id = ? AND user_id = ?
                   AND (status != 'submitted' OR confirmed_job_id IS NULL OR confirmed_job_id != ?)""",
            (job_id, int(time.time()), run_id, user_id, job_id),
        )
        from .conversations import _event

        if changed.rowcount:
            _event(conn, run_id, "submitted", {"job_id": job_id})
        conn.commit()
    finally:
        conn.close()


def existing_job(user_id: int, run_id: str) -> int | None:
    conn = open_db()
    try:
        row = conn.execute(
            "SELECT id FROM community_creative_jobs WHERE agent_run_id = ? AND user_id = ?",
            (run_id, user_id),
        ).fetchone()
        return int(row["id"]) if row else None
    finally:
        conn.close()


def view_run(user_id: int, run_id: str) -> AgentRunView:
    row = read_run(user_id, run_id)
    return AgentRunView(
        run_id=run_id,
        status=row["status"],
        message=row["message"],
        reply=json.loads(row.get("reply_json") or "{}") or None,
        plan=(
            CreationPlan.model_validate_json(row["plan_json"])
            if row["plan_json"]
            else None
        ),
        steps=json.loads(row["trace_json"]),
        job_id=row["confirmed_job_id"],
        error_code=row["error_code"],
        expires_at=row["expires_at"],
        conversation_id=row.get("conversation_id"),
    )


def reserve_confirmation(user_id: int, run_id: str) -> None:
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """SELECT r.status,r.expires_at,c.latest_run_id FROM photo_agent_runs r
            JOIN photo_agent_conversations c ON c.id=r.conversation_id
            WHERE r.id=? AND r.user_id=? AND c.user_id=?""",
            (run_id, user_id, user_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "agent run not found")
        if row["latest_run_id"] != run_id:
            raise HTTPException(409, "plan superseded by a newer turn")
        if row["status"] == "confirming":
            raise HTTPException(409, "confirmation in progress; query the run again")
        if row["status"] != "awaiting_confirmation" or row["expires_at"] <= int(
            time.time()
        ):
            raise HTTPException(409, "no confirmable agent plan")
        conn.execute(
            "UPDATE photo_agent_runs SET status='confirming',updated_at=? WHERE id=?",
            (int(time.time()), run_id),
        )


def release_confirmation(user_id: int, run_id: str) -> None:
    with closing(open_db()) as conn, conn:
        conn.execute(
            "UPDATE photo_agent_runs SET status='awaiting_confirmation' WHERE id=? AND user_id=? AND status='confirming'",
            (run_id, user_id),
        )
