"""Owner checks and short database transactions; no model/network calls here."""

from contextlib import closing
import json, time, uuid
from fastapi import HTTPException
from app.core.database import open_db


def owned(conn, user_id: int, reference_id: int):
    row = conn.execute(
        "SELECT * FROM photo_references WHERE id=? AND user_id=? AND deleted_at IS NULL",
        (reference_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "参考不存在或已删除")
    return row


def list_owned(user_id: int, before: int | None = None):
    with closing(open_db()) as conn:
        rows = conn.execute(
            """SELECT r.id,r.title,r.created_at,r.source_post_id,
            (SELECT status FROM reference_plan_versions v WHERE v.reference_id=r.id ORDER BY v.id DESC LIMIT 1) AS status
            FROM photo_references r WHERE user_id=? AND deleted_at IS NULL AND (? IS NULL OR r.id<?)
            ORDER BY r.id DESC LIMIT 21""",
            (user_id, before, before),
        ).fetchall()
    items = [
        {**dict(row), "image_url": f"/references/{row['id']}/image?variant=thumb"}
        for row in rows[:20]
    ]
    return {"items": items, "next_cursor": items[-1]["id"] if len(rows) > 20 else None}


def detail(user_id: int, reference_id: int):
    with closing(open_db()) as conn:
        row = owned(conn, user_id, reference_id)
        versions = conn.execute(
            """SELECT id,goal,status,analysis_json,plans_json,error,created_at
            FROM reference_plan_versions WHERE reference_id=? ORDER BY id DESC LIMIT 20""",
            (reference_id,),
        ).fetchall()
    return {
        "id": row["id"],
        "title": row["title"],
        "image_url": f"/references/{reference_id}/image?variant=preview",
        "source_post_id": row["source_post_id"],
        "versions": [
            {
                **{k: v[k] for k in ("id", "goal", "status", "error", "created_at")},
                "analysis": json.loads(v["analysis_json"]),
                "plans": json.loads(v["plans_json"]),
            }
            for v in versions
        ],
    }


def request_plans(user_id, reference_id, request):
    now = int(time.time())
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        owned(conn, user_id, reference_id)
        old = conn.execute(
            "SELECT id,goal FROM reference_plan_versions WHERE reference_id=? AND request_id=?",
            (reference_id, request.request_id),
        ).fetchone()
        if old:
            if old["goal"] != request.goal:
                raise HTTPException(409, "同一请求编号不能对应不同要求")
            return {"version_id": old["id"]}
        if conn.execute(
            "SELECT 1 FROM reference_plan_versions WHERE reference_id=? AND status IN ('queued','running')",
            (reference_id,),
        ).fetchone():
            raise HTTPException(409, "这张参考正在分析，完成后可以继续修改方案")
        pending = conn.execute(
            "SELECT COUNT(*) FROM reference_plan_versions WHERE status IN ('queued','running')"
        ).fetchone()[0]
        personal = conn.execute(
            """SELECT COUNT(*) FROM reference_plan_versions v JOIN photo_references r ON r.id=v.reference_id
            WHERE r.user_id=? AND v.status IN ('queued','running')""",
            (user_id,),
        ).fetchone()[0]
        if pending >= 20 or personal >= 3:
            raise HTTPException(429, "分析任务较多，请等当前任务完成")
        analysis = conn.execute(
            "SELECT analysis_json FROM reference_plan_versions WHERE reference_id=? AND status='success' ORDER BY id DESC LIMIT 1",
            (reference_id,),
        ).fetchone()
        cur = conn.execute(
            """INSERT INTO reference_plan_versions(reference_id,request_id,goal,analysis_json,created_at)
            VALUES(?,?,?,?,?)""",
            (
                reference_id,
                request.request_id,
                request.goal,
                analysis["analysis_json"] if analysis else "{}",
                now,
            ),
        )
        return {"version_id": cur.lastrowid}


def claim():
    now = int(time.time())
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE reference_plan_versions SET status='failed',error='服务中断，请主动重新生成；未自动重复分析',token='' WHERE status='running' AND lease_expires_at<=?",
            (now,),
        )
        row = conn.execute(
            """SELECT v.*,r.user_id FROM reference_plan_versions v JOIN photo_references r ON r.id=v.reference_id
            WHERE v.status='queued' AND r.deleted_at IS NULL ORDER BY v.id LIMIT 1"""
        ).fetchone()
        if row is None:
            return None
        token = uuid.uuid4().hex
        conn.execute(
            "UPDATE reference_plan_versions SET status='running',token=?,lease_expires_at=? WHERE id=?",
            (token, now + 90, row["id"]),
        )
        return {**dict(row), "token": token}


def active(version_id, token):
    with closing(open_db()) as conn:
        return (
            conn.execute(
                """SELECT 1 FROM reference_plan_versions v JOIN photo_references r ON r.id=v.reference_id
            WHERE v.id=? AND v.token=? AND v.status='running' AND r.deleted_at IS NULL AND v.lease_expires_at>?""",
                (version_id, token, int(time.time())),
            ).fetchone()
            is not None
        )


def finish(row, analysis, plans, error=""):
    with closing(open_db()) as conn, conn:
        conn.execute(
            """UPDATE reference_plan_versions SET status=?,analysis_json=?,plans_json=?,error=?,finished_at=?,token=''
            WHERE id=? AND token=? AND status='running' AND lease_expires_at>?
            AND EXISTS(SELECT 1 FROM photo_references r WHERE r.id=reference_id AND r.deleted_at IS NULL)""",
            (
                "failed" if error else "success",
                json.dumps(analysis, ensure_ascii=False),
                json.dumps(plans, ensure_ascii=False),
                error,
                int(time.time()),
                row["id"],
                row["token"],
                int(time.time()),
            ),
        )


def selected_plan(user_id, reference_id, version_id, index):
    view = detail(user_id, reference_id)
    version = next(
        (v for v in view["versions"] if v["id"] == version_id and v["status"] == "success"), None
    )
    if version is None or index < 0 or index >= len(version["plans"]):
        raise HTTPException(404, "拍摄方案不存在")
    return version["plans"][index]


def delete(user_id, reference_id):
    with closing(open_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        owned(conn, user_id, reference_id)
        conn.execute(
            "UPDATE photo_references SET deleted_at=? WHERE id=?", (int(time.time()), reference_id)
        )
        conn.execute(
            "UPDATE reference_plan_versions SET status='failed',token='',error='参考已删除' WHERE reference_id=? AND status IN ('queued','running')",
            (reference_id,),
        )
    return {"deleted": True}
