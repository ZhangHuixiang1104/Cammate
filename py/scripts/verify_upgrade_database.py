"""Run only against a SQLite backup copy; compare all original columns after migration."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
path = Path(os.environ['APP_DB_PATH'])
if 'validation-1.12' not in path.name:
    raise RuntimeError('validation copy required')

def signature(conn, table, columns):
    quote=lambda value: '"'+value.replace('"','""')+'"'
    rows=conn.execute('SELECT '+','.join(map(quote,columns))+' FROM '+quote(table)).fetchall()
    hashes=sorted(hashlib.sha256(repr(tuple(row)).encode()).hexdigest() for row in rows)
    return hashlib.sha256(''.join(hashes).encode()).hexdigest(), len(rows)

conn=sqlite3.connect(path)
tables=[row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
before={table:([row[1] for row in conn.execute('PRAGMA table_info("'+table+'")')],None) for table in tables}
before={table:(cols,signature(conn,table,cols)) for table,(cols,_) in before.items()}
conn.close()
from app.core.database import ensure_db
ensure_db()
conn=sqlite3.connect(path)
assert conn.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
assert not conn.execute('PRAGMA foreign_key_check').fetchall()
for table,(cols,expected) in before.items():
    assert signature(conn,table,cols)==expected, 'existing records changed: '+table
assert not next(row for row in conn.execute('PRAGMA table_info(community_creative_jobs)') if row[1]=='reference_post_id')[3]
assert {'image_width','image_height'} <= {row[1] for row in conn.execute('PRAGMA table_info(community_posts)')}
assert conn.execute("SELECT name FROM sqlite_master WHERE name='creative_job_assets'").fetchone()
assert conn.execute("SELECT name FROM sqlite_master WHERE name='photo_references'").fetchone()
assert conn.execute("SELECT name FROM sqlite_master WHERE name='creative_job_deletions'").fetchone()
print(json.dumps({'migration_copy_verified':True,'tables_verified':len(before),
                  'jobs_preserved':before['community_creative_jobs'][1][1], 'original_rows_unchanged':True}))
conn.close()
