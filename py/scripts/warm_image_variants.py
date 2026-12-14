"""Precompute list previews without altering originals or invoking paid APIs."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.database import open_db
from app.services.community.post_media import read_post_image

conn = open_db()
try:
    ids = [row['id'] for row in conn.execute("SELECT id FROM community_posts WHERE moderation_status='published'")]
finally:
    conn.close()
saved = 0
for post_id in ids:
    for variant in ('thumb_320', 'thumb_640'):
        saved += len(read_post_image(post_id, variant).body)
print(json.dumps({'posts': len(ids), 'variants': len(ids)*2, 'preview_bytes': saved, 'originals_modified': False}))
