def ensure_schema(conn):
    statements = """
        CREATE TABLE IF NOT EXISTS photo_references (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
            source_post_id INTEGER REFERENCES community_posts(id) ON DELETE SET NULL,
            title TEXT NOT NULL, storage_provider TEXT NOT NULL, storage_key TEXT NOT NULL,
            sha256 TEXT NOT NULL, request_id TEXT NOT NULL, input_hash TEXT NOT NULL,
            created_at INTEGER NOT NULL, deleted_at INTEGER, purged_at INTEGER,
            UNIQUE(user_id,request_id));
        CREATE INDEX IF NOT EXISTS idx_reference_owner ON photo_references(user_id,deleted_at,id);
        CREATE TABLE IF NOT EXISTS reference_plan_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, reference_id INTEGER NOT NULL REFERENCES photo_references(id),
            request_id TEXT NOT NULL, goal TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
            analysis_json TEXT NOT NULL DEFAULT '{}', plans_json TEXT NOT NULL DEFAULT '[]',
            token TEXT NOT NULL DEFAULT '', lease_expires_at INTEGER, error TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL, finished_at INTEGER, UNIQUE(reference_id,request_id));
        CREATE UNIQUE INDEX IF NOT EXISTS idx_reference_active ON reference_plan_versions(reference_id)
            WHERE status IN ('queued','running');
    """
    for statement in statements.split(";"):
        if statement.strip():
            conn.execute(statement)
