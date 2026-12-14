"""Conversation ownership, durable admission, execution leases and replayable events."""

from contextlib import closing
import hashlib
import json
import time
import uuid

from fastapi import HTTPException
from app.core.database import open_db
from app.models.photo_agent import TurnInput
from .config import AgentSettings
from .store import PLAN_TTL_SECONDS, view_run
from . import attachments

ACTIVE = ("queued", "running", "confirming")


def _event(conn, run_id: str, kind: str, data: dict) -> None:
    conn.execute(
        "INSERT INTO photo_agent_events(run_id,event_type,data_json,created_at) VALUES (?,?,?,?)",
        (run_id, kind, json.dumps(data, ensure_ascii=False), int(time.time())),
    )


def create(user_id: int, title: str) -> dict:
    now, cid = int(time.time()), uuid.uuid4().hex
    with closing(open_db()) as conn, conn:
        conn.execute(
            "INSERT INTO photo_agent_conversations(id,user_id,title,created_at,updated_at) VALUES (?,?,?,?,?)",
            (cid, user_id, title, now, now),
        )
    return read(user_id, cid)


def list_owned(user_id: int, limit: int = 30) -> list[dict]:
    with closing(open_db()) as conn:
        return [
            dict(r)
            for r in conn.execute(
                """SELECT id,title,latest_run_id,updated_at
            FROM photo_agent_conversations WHERE user_id=? ORDER BY updated_at DESC,id DESC LIMIT ?""",
                (user_id, limit),
            )
        ]


def read(user_id: int, cid: str) -> dict:
    with closing(open_db()) as conn:
        row = conn.execute(
            """SELECT id,title,latest_run_id,created_at,updated_at,reference_id,
                   (image_base64 != '' AND image_expires_at > CAST(strftime('%s','now') AS INTEGER)) AS has_photo
            FROM photo_agent_conversations WHERE id=? AND user_id=?""",
            (cid, user_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "conversation not found")
        runs = conn.execute(
            """SELECT id,goal,status,message,reply_json,plan_json,created_at,
            EXISTS(SELECT 1 FROM photo_agent_attachments a WHERE a.run_id=photo_agent_runs.id
                   AND a.expires_at>CAST(strftime('%s','now') AS INTEGER)) AS has_attachment
            FROM photo_agent_runs
            WHERE conversation_id=? AND user_id=? ORDER BY created_at DESC,rowid DESC LIMIT 50""",
            (cid, user_id),
        ).fetchall()
        turns = []
        for run in reversed(runs):
            item = dict(run)
            item["reply"] = json.loads(item.pop("reply_json") or "{}") or None
            item["has_plan"] = bool(item.pop("plan_json"))
            item["image_url"] = (
                f"/agent/runs/{item['id']}/photo" if item.pop("has_attachment") else None
            )
            turns.append(item)
        return {**dict(row), "turns": turns}


def submit(user_id: int, cid: str, request: TurnInput, settings: AgentSettings):
    now, run_id = int(time.time()), uuid.uuid4().hex
    excluded = {"request_id"}
    if request.reference_id is None:
        excluded.add("reference_id")
    if not request.clear_photo:
        excluded.add("clear_photo")
    fingerprint = hashlib.sha256(request.model_dump_json(exclude=excluded).encode()).hexdigest()
    preview = attachments.prepare(request.image_base64)
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        convo = conn.execute(
            "SELECT * FROM photo_agent_conversations WHERE id=? AND user_id=?",
            (cid, user_id),
        ).fetchone()
        if convo is None:
            raise HTTPException(404, "conversation not found")
        previous = conn.execute(
            "SELECT id,input_hash FROM photo_agent_runs WHERE conversation_id=? AND request_id=?",
            (cid, request.request_id),
        ).fetchone()
        if previous:
            if previous["input_hash"] != fingerprint:
                raise HTTPException(409, "request_id already used for different input")
            existing_id = previous["id"]
        else:
            active = conn.execute(
                "SELECT COUNT(*) FROM photo_agent_runs WHERE conversation_id=? AND status IN ('queued','running','confirming')",
                (cid,),
            ).fetchone()[0]
            if active:
                raise HTTPException(409, "conversation already has an active run")
            total, owned = conn.execute(
                """SELECT COUNT(*),COALESCE(SUM(user_id=?),0) FROM photo_agent_runs
                WHERE status IN ('queued','running')""",
                (user_id,),
            ).fetchone()
            if total >= settings.max_pending or owned >= settings.max_user_pending:
                raise HTTPException(429, "agent queue is full; retry later")
            image = request.image_base64 or (
                convo["image_base64"]
                if not request.clear_photo and convo["image_expires_at"] > now
                else ""
            )
            conn.execute(
                """INSERT INTO photo_agent_runs
                (id,user_id,status,goal,image_base64,expires_at,created_at,updated_at,conversation_id,request_id,input_hash,place_tag)
                VALUES (?,?,'queued',?,?,?,?,?,?,?,?,?)""",
                (
                    run_id,
                    user_id,
                    request.goal,
                    image,
                    now + PLAN_TTL_SECONDS,
                    now,
                    now,
                    cid,
                    request.request_id,
                    fingerprint,
                    request.place_tag,
                ),
            )
            conn.execute(
                """UPDATE photo_agent_conversations SET latest_run_id=?,image_base64=?,image_expires_at=?,updated_at=?
                WHERE id=? AND user_id=?""",
                (run_id, image, now + PLAN_TTL_SECONDS, now, cid, user_id),
            )
            if request.reference_id:
                from app.services.reference_library.store import owned

                owned(conn, user_id, request.reference_id)
            conn.execute(
                "UPDATE photo_agent_runs SET reference_id=? WHERE id=?",
                (request.reference_id, run_id),
            )
            conn.execute(
                "UPDATE photo_agent_conversations SET reference_id=? WHERE id=?",
                (request.reference_id, cid),
            )
            if request.location:
                conn.execute(
                    "UPDATE photo_agent_runs SET location_json=? WHERE id=?",
                    (request.location.model_dump_json(), run_id),
                )
            attachments.insert(conn, user_id, run_id, preview, now)
            _event(conn, run_id, "queued", {"run_id": run_id})
            existing_id = run_id
    return view_run(user_id, existing_id)


def claim(settings: AgentSettings) -> dict | None:
    now, token = int(time.time()), uuid.uuid4().hex
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM photo_agent_runs WHERE status='queued' ORDER BY created_at,rowid LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE photo_agent_runs SET status='running',claim_token=?,lease_expires_at=?,updated_at=? WHERE id=? AND status='queued'",
            (token, now + settings.lease_seconds, now, row["id"]),
        )
        _event(conn, row["id"], "run_started", {"run_id": row["id"]})
        return {**dict(row), "claim_token": token}


def heartbeat(run_id: str, token: str, seconds: int) -> bool:
    with closing(open_db()) as conn, conn:
        cur = conn.execute(
            "UPDATE photo_agent_runs SET lease_expires_at=?,updated_at=? WHERE id=? AND claim_token=? AND status='running'",
            (int(time.time()) + seconds, int(time.time()), run_id, token),
        )
        return cur.rowcount == 1


def active(run_id: str, token: str) -> bool:
    with closing(open_db()) as conn:
        return (
            conn.execute(
                "SELECT 1 FROM photo_agent_runs WHERE id=? AND claim_token=? AND status='running'",
                (run_id, token),
            ).fetchone()
            is not None
        )


def emit(run_id: str, token: str, kind: str, data: dict) -> bool:
    with closing(open_db()) as conn, conn:
        # Serialize status check and event insertion against cancellation/recovery.
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT 1 FROM photo_agent_runs WHERE id=? AND claim_token=? AND status='running'",
            (run_id, token),
        ).fetchone()
        if row is None:
            return False
        _event(conn, run_id, kind, data)
        return True


def finish(
    user_id: int,
    run_id: str,
    token: str,
    *,
    status: str,
    message: str,
    steps: list,
    history: list,
    plan=None,
    error_code: str = "",
    reply: dict | None = None,
) -> bool:
    with closing(open_db()) as conn, conn:
        cur = conn.execute(
            """UPDATE photo_agent_runs SET status=?,message=?,trace_json=?,history_json=?,plan_json=?,
            error_code=?,reply_json=?,location_json='{}',lease_expires_at=NULL,updated_at=?,image_base64=CASE WHEN ?='awaiting_confirmation' THEN image_base64 ELSE '' END
            WHERE id=? AND user_id=? AND claim_token=? AND status='running'""",
            (
                status,
                message[:2000],
                json.dumps(steps, ensure_ascii=False),
                json.dumps(history, ensure_ascii=False),
                plan.model_dump_json() if plan else None,
                error_code,
                json.dumps(reply or {}, ensure_ascii=False),
                int(time.time()),
                status,
                run_id,
                user_id,
                token,
            ),
        )
        if not cur.rowcount:
            return False
        _event(
            conn,
            run_id,
            "plan_ready" if plan else ("error" if status == "failed" else "answer"),
            {"message": message[:2000], "status": status, "error_code": error_code},
        )
        _event(conn, run_id, "done", {"run_id": run_id, "status": status})
        return True


def context(user_id: int, cid: str | None, run_id: str, settings: AgentSettings) -> list:
    if not cid:
        return []
    with closing(open_db()) as conn:
        rows = conn.execute(
            """SELECT history_json FROM photo_agent_runs
            WHERE conversation_id=? AND user_id=? AND id!=? AND status IN ('completed','awaiting_confirmation','submitted')
            AND history_json!='[]' ORDER BY created_at DESC,rowid DESC LIMIT ?""",
            (cid, user_id, run_id, settings.history_turns),
        ).fetchall()
    turns, size = [], 0
    for row in rows:
        if size + len(row["history_json"]) > settings.history_chars:
            break
        turns.append(json.loads(row["history_json"]))
        size += len(row["history_json"])
    return [msg for turn in reversed(turns) for msg in turn]


def cancel(user_id: int, run_id: str):
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT status FROM photo_agent_runs WHERE id=? AND user_id=?",
            (run_id, user_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "agent run not found")
        if row["status"] in ("queued", "running", "awaiting_confirmation"):
            conn.execute(
                "UPDATE photo_agent_runs SET status='canceled',image_base64='',location_json='{}',plan_json=NULL,lease_expires_at=NULL,updated_at=? WHERE id=?",
                (int(time.time()), run_id),
            )
            _event(conn, run_id, "done", {"run_id": run_id, "status": "canceled"})
        elif row["status"] != "canceled":
            raise HTTPException(409, "run cannot be canceled; cancel submitted jobs separately")
    return view_run(user_id, run_id)


def recover() -> int:
    now = int(time.time())
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            """SELECT id FROM photo_agent_runs WHERE
            (conversation_id IS NOT NULL AND
             ((status='running' AND lease_expires_at<=?) OR (status='queued' AND expires_at<=?)))
            OR (conversation_id IS NULL AND status='running' AND updated_at<?)""",
            (now, now, now - 330),
        ).fetchall()
        for row in rows:
            conn.execute(
                """UPDATE photo_agent_runs SET status='failed',image_base64='',location_json='{}',lease_expires_at=NULL,
                error_code='interrupted',message='运行中断或排队过期，请重试',updated_at=? WHERE id=?""",
                (now, row["id"]),
            )
            _event(
                conn,
                row["id"],
                "error",
                {"error_code": "interrupted", "message": "运行中断或排队过期，请重试"},
            )
            _event(conn, row["id"], "done", {"status": "failed"})
        conn.execute("DELETE FROM photo_agent_attachments WHERE expires_at<=?", (now,))
        # Confirmation interrupted before marking its durable job link: allow retry.
        conn.execute(
            """UPDATE photo_agent_runs SET status='awaiting_confirmation' WHERE status='confirming'
            AND updated_at<?""",
            (now - 120,),
        )
        conn.execute(
            "UPDATE photo_agent_runs SET image_base64='',location_json='{}' WHERE expires_at<=?",
            (now,),
        )
        conn.execute(
            "UPDATE photo_agent_conversations SET image_base64='' WHERE image_expires_at<=?",
            (now,),
        )
        return len(rows)


def events(user_id: int, run_id: str, after: int, limit: int = 100) -> list[dict]:
    # No private image, raw model history or reasoning fields in this projection.
    with closing(open_db()) as conn:
        if (
            conn.execute(
                "SELECT 1 FROM photo_agent_runs WHERE id=? AND user_id=?",
                (run_id, user_id),
            ).fetchone()
            is None
        ):
            raise HTTPException(404, "agent run not found")
        return [
            {"id": r["id"], "type": r["event_type"], "data": json.loads(r["data_json"])}
            for r in conn.execute(
                "SELECT * FROM photo_agent_events WHERE run_id=? AND id>? ORDER BY id LIMIT ?",
                (run_id, after, limit),
            )
        ]
