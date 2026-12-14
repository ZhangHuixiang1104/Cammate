from contextlib import closing
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from app.core import database
from app.core.config import SETTINGS
from app.models.schemas import AuthUser
from app.api.deps import require_user
from app.services.community import post_media, media
from app.services.community.creation_queries import list_creations


class ProductMediaTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        settings = replace(SETTINGS, db_path=root/'db.sqlite', community_upload_dir=root/'uploads')
        settings.community_upload_dir.mkdir()
        for module in (database, post_media, media):
            p = patch.object(module, 'SETTINGS', settings); p.start(); self.addCleanup(p.stop)
        p = patch.dict('os.environ', {'COMMUNITY_IMAGE_CACHE_DIR': str(root/'cache')}); p.start(); self.addCleanup(p.stop)
        database.ensure_db()
        self.path = settings.community_upload_dir/'original.jpg'
        Image.new('RGB', (1000, 800), 'blue').save(self.path, 'JPEG')
        self.original = self.path.read_bytes()
        with closing(database.open_db()) as conn, conn:
            for user_id in (1, 2):
                conn.execute("INSERT INTO users(id,email,password_hash,password_salt,nickname,created_at) VALUES (?,?, 'h','s','u',0)", (user_id, f'{user_id}@example.invalid'))
            conn.execute("INSERT INTO community_posts(id,user_id,image_path,scene_type,place_tag,rating,created_at) VALUES (1,1,?,'general','',5,0)", (str(self.path),))
        self.cache = root/'cache'

    def test_variants_keep_original_and_fit_declared_dimensions(self):
        image = post_media.read_post_image(1, 'thumb_320')
        self.assertEqual(image.media_type, 'image/webp')
        with Image.open(BytesIO(image.body)) as decoded:
            self.assertEqual(decoded.size, (320, 256))
        self.assertLess(len(image.body), len(self.original))
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(post_media.read_post_image(1).body, self.original)

    def test_concurrent_generation_has_one_complete_cached_variant(self):
        with ThreadPoolExecutor(8) as executor:
            images = list(executor.map(lambda _: post_media.read_post_image(1, 'thumb_640'), range(12)))
        self.assertEqual(len({image.etag for image in images}), 1)
        self.assertEqual(len(list(self.cache.glob('*.webp'))), 1)
        self.assertEqual(list(self.cache.glob('*.tmp')), [])

    def test_changed_source_produces_a_new_preview(self):
        first = post_media.read_post_image(1, 'thumb_320')
        Image.new('RGB', (1000, 800), 'red').save(self.path, 'JPEG')
        second = post_media.read_post_image(1, 'thumb_320')
        self.assertNotEqual(first.etag, second.etag)

    def test_hidden_post_cannot_reuse_a_cached_preview(self):
        post_media.read_post_image(1, 'thumb_320')
        with closing(database.open_db()) as conn, conn:
            conn.execute("UPDATE community_posts SET moderation_status='hidden' WHERE id=1")
        with self.assertRaises(Exception) as caught:
            post_media.read_post_image(1, 'thumb_320')
        self.assertEqual(caught.exception.status_code, 404)

    def test_media_reads_do_not_create_views_and_detail_events_are_deduplicated(self):
        post_media.read_post_image(1)
        post_media.read_post_image(1, 'thumb_320')
        with closing(database.open_db()) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM community_post_signals').fetchone()[0], 0)
        post_media.record_post_view(1, 2); post_media.record_post_view(1, 2)
        with closing(database.open_db()) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM community_post_signals').fetchone()[0], 1)

    def test_http_auth_validation_precedes_conditional_cache_response(self):
        from app.api.routes.community import router
        app = FastAPI(); app.include_router(router)
        with TestClient(app) as client:
            response = client.get('/community/posts/1/image?variant=thumb_320')
            self.assertEqual(response.status_code, 401)
            app.dependency_overrides[require_user] = lambda: AuthUser(1, '1@example.invalid', 'u', 't')
            response = client.get('/community/posts/1/image?variant=thumb_320')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['cache-control'], 'private, no-cache')
            etag = response.headers['etag']
            cached = client.get('/community/posts/1/image?variant=thumb_320', headers={'If-None-Match': 'W/'+etag})
            self.assertEqual(cached.status_code, 304); self.assertEqual(cached.content, b'')
            app.dependency_overrides.clear()
            self.assertEqual(client.get('/community/posts/1/image', headers={'If-None-Match':etag}).status_code,401)
            app.dependency_overrides[require_user] = lambda: AuthUser(1, '1@example.invalid', 'u', 't')
            self.assertEqual(client.get('/community/posts/1/image?variant=evil').status_code,422)

    def test_task_history_is_owner_scoped_and_excludes_image_payloads(self):
        with closing(database.open_db()) as conn, conn:
            for user_id in (1, 2, 1):
                conn.execute("INSERT INTO community_creative_jobs(user_id,job_type,reference_post_id,created_at,updated_at,result_image_base64) VALUES (?,'compose',1,0,0,'sensitive-image')", (user_id,))
        page = list_creations(1, limit=1)
        self.assertEqual(len(page['items']), 1)
        self.assertIsNotNone(page['next_cursor'])
        second = list_creations(1, limit=1, before=page['next_cursor'])
        self.assertNotEqual(page['items'][0]['job_id'], second['items'][0]['job_id'])
        self.assertNotIn('sensitive-image', str(page))
        self.assertEqual(len(list_creations(2)['items']), 1)

    def test_conversation_photo_uses_conversation_retention_and_enforces_owner_and_expiry(self):
        import base64, time
        from fastapi import HTTPException
        from app.services.photo_agent.media import conversation_preview
        now = int(time.time())
        with closing(database.open_db()) as conn, conn:
            conn.execute("INSERT INTO photo_agent_conversations(id,user_id,title,image_base64,image_expires_at,created_at,updated_at) VALUES ('private',1,'photo',?,?,?,?)",
                         (base64.b64encode(self.original).decode(),now+900,now,now))
        # Runs may have already discarded their copy after completing. The live
        # conversation still owns its retained input for follow-up turns.
        with Image.open(BytesIO(conversation_preview(1,'private'))) as decoded:
            self.assertLessEqual(max(decoded.size),640)
        with self.assertRaises(HTTPException) as denied:
            conversation_preview(2,'private')
        self.assertEqual(denied.exception.status_code,404)
        with patch('app.services.photo_agent.media.time.time',return_value=now+901), self.assertRaises(HTTPException) as expired:
            conversation_preview(1,'private')
        self.assertEqual(expired.exception.status_code,404)


if __name__ == '__main__': unittest.main()
