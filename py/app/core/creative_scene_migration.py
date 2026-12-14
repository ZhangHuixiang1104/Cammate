"""Allow a private scene upload without inventing a public community post.

Uses SQLite's generalized ALTER TABLE procedure, preserving rows, indices,
triggers, referencing events and the AUTOINCREMENT high-water mark.
"""
import re
import sqlite3


def allow_uploaded_scenes(conn: sqlite3.Connection) -> None:
    def needs_change():
        return any(row["name"] == "reference_post_id" and row["notnull"]
                   for row in conn.execute("PRAGMA table_info(community_creative_jobs)"))

    if not needs_change():
        return
    conn.commit()
    foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not needs_change():
            conn.commit()
            return
        original = conn.execute("SELECT sql FROM sqlite_schema WHERE type='table' AND name='community_creative_jobs'").fetchone()[0]
        revised, count = re.subn(r"(\breference_post_id\s+INTEGER)\s+NOT\s+NULL\b", r"\1", original, flags=re.I)
        if count != 1:
            raise RuntimeError("unexpected creative job schema; migration aborted")
        revised = revised.replace("community_creative_jobs", "community_creative_jobs_v18", 1)
        objects = conn.execute("SELECT type,name,sql FROM sqlite_schema WHERE tbl_name='community_creative_jobs' AND type IN ('index','trigger') AND sql IS NOT NULL").fetchall()
        views = [row for row in conn.execute("SELECT name,sql FROM sqlite_schema WHERE type='view'")
                 if re.search(r"\bcommunity_creative_jobs\b", row["sql"], re.I)]
        sequence = conn.execute("SELECT seq FROM sqlite_sequence WHERE name='community_creative_jobs'").fetchone()
        columns = ','.join('"' + row["name"].replace('"','""') + '"'
                           for row in conn.execute("PRAGMA table_info(community_creative_jobs)"))
        before = conn.execute("SELECT COUNT(*) FROM community_creative_jobs").fetchone()[0]
        conn.execute(revised)
        conn.execute(f"INSERT INTO community_creative_jobs_v18({columns}) SELECT {columns} FROM community_creative_jobs")
        for view in views:
            conn.execute('DROP VIEW "' + view["name"].replace('"','""') + '"')
        conn.execute("DROP TABLE community_creative_jobs")
        conn.execute("ALTER TABLE community_creative_jobs_v18 RENAME TO community_creative_jobs")
        for item in objects:
            conn.execute(item["sql"])
        for view in views:
            conn.execute(view["sql"])
        if sequence is not None:
            conn.execute("UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name='community_creative_jobs'", (sequence[0],))
        if conn.execute("SELECT COUNT(*) FROM community_creative_jobs").fetchone()[0] != before:
            raise RuntimeError("creative job migration row mismatch")
        if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise RuntimeError("creative job migration foreign key mismatch")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute(f"PRAGMA foreign_keys={int(bool(foreign_keys))}")
