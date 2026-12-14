"""Additive, repeatable SQLite migration. No existing photos or jobs are rewritten."""

import sqlite3


def migrate(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS photo_agent_conversations (
        id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
        title TEXT NOT NULL, image_base64 TEXT NOT NULL DEFAULT '',
        image_expires_at INTEGER NOT NULL DEFAULT 0, latest_run_id TEXT,
        created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS photo_analysis_cache (
        user_id INTEGER NOT NULL REFERENCES users(id), cache_key TEXT NOT NULL,
        result_json TEXT NOT NULL DEFAULT '', reservation TEXT NOT NULL DEFAULT '',
        reserved_until INTEGER NOT NULL DEFAULT 0, expires_at INTEGER NOT NULL,
        PRIMARY KEY(user_id,cache_key))"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_photo_analysis_expiry ON photo_analysis_cache(expires_at)"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS creative_generation_operations (
        job_id INTEGER PRIMARY KEY REFERENCES community_creative_jobs(id),
        operation_id TEXT NOT NULL UNIQUE, phase TEXT NOT NULL,
        updated_at INTEGER NOT NULL)"""
    )
    conversation_columns = {
        r[1] for r in conn.execute("PRAGMA table_info(photo_agent_conversations)")
    }
    if "reference_id" not in conversation_columns:
        conn.execute("ALTER TABLE photo_agent_conversations ADD COLUMN reference_id INTEGER")
    columns = {r[1] for r in conn.execute("PRAGMA table_info(photo_agent_runs)")}
    additions = {
        "reference_id": "INTEGER",
        "conversation_id": "TEXT REFERENCES photo_agent_conversations(id)",
        "request_id": "TEXT",
        "input_hash": "TEXT NOT NULL DEFAULT ''",
        "reply_json": "TEXT NOT NULL DEFAULT '{}'",
        "history_json": "TEXT NOT NULL DEFAULT '[]'",
        "claim_token": "TEXT",
        "lease_expires_at": "INTEGER",
        "place_tag": "TEXT NOT NULL DEFAULT ''",
        "location_json": "TEXT NOT NULL DEFAULT '{}'",
    }
    for name, definition in additions.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE photo_agent_runs ADD COLUMN {name} {definition}")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS photo_agent_attachments (
        run_id TEXT PRIMARY KEY REFERENCES photo_agent_runs(id), user_id INTEGER NOT NULL REFERENCES users(id),
        preview BLOB NOT NULL, sha256 TEXT NOT NULL, expires_at INTEGER NOT NULL, created_at INTEGER NOT NULL)"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_agent_attachment_expiry ON photo_agent_attachments(expires_at)"
    )
    conn.execute(
        """CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_turn_request
        ON photo_agent_runs(conversation_id, request_id) WHERE request_id IS NOT NULL"""
    )
    conn.execute(
        """CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_active_conversation
        ON photo_agent_runs(conversation_id)
        WHERE conversation_id IS NOT NULL AND status IN ('queued','running','confirming')"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_agent_queue ON photo_agent_runs(status, created_at)"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS photo_agent_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES photo_agent_runs(id),
        event_type TEXT NOT NULL, data_json TEXT NOT NULL, created_at INTEGER NOT NULL)"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_agent_events ON photo_agent_events(run_id,id)")
