"""Private creation media, safe error reporting and flexible guidance. No model calls."""
import base64
from contextlib import closing
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from app.core import database
from app.core.config import SETTINGS
from app.services import creative_storage
from app.services.community import creation_assets, creation_media, generation_recovery
from app.services.community.creation_queries import list_creations
from app.services.community.creation_details import read_creation
from providers.image_diagnostics import rejection, public_failure
from providers.vision.guidance import decision_events
from providers.vision.prompts import _build_prompt


class CreationUpgradeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.settings = replace(SETTINGS, db_path=root/'db.sqlite',
                                community_creative_result_dir=root/'results', creative_storage_provider='local')
        for module in (database, creative_storage, creation_media):
            guard = patch.object(module, 'SETTINGS', self.settings)
            guard.start(); self.addCleanup(guard.stop)
        database.ensure_db()
        self.now = int(time.time())
        picture = BytesIO()
        Image.new('RGB', (1400, 1000), 'blue').save(picture, 'PNG')
        self.original = picture.getvalue()
        self.encoded = base64.b64encode(self.original).decode()
        stored = creation_assets._OBJECT_STORAGE.store_image(1, 'result', self.encoded)
        with closing(database.open_db()) as conn, conn:
            for user_id in (1, 2):
                conn.execute("INSERT INTO users(id,email,password_hash,password_salt,nickname,created_at) VALUES (?,?,'h','s','u',0)",
                             (user_id, f'{user_id}@test.invalid'))
            conn.execute("""INSERT INTO community_creative_jobs
                (id,user_id,job_type,status,created_at,updated_at,finished_at,
                 result_storage_provider,result_storage_key,sha256)
                VALUES (1,1,'compose','success',?,?,?,?,?,?)""",
                (self.now,self.now,self.now,stored.provider,stored.storage_key,stored.sha256))

    def test_private_scene_success_has_its_own_result_thumbnail(self):
        item = list_creations(1)['items'][0]
        self.assertEqual(item['thumbnail_url'], '/agent/jobs/1/image?variant=thumb')
        self.assertIsNone(item['reference_post_id'])
        self.assertNotIn('result_storage_key', item)
        detail = read_creation(1, 1)
        self.assertEqual(detail['preview_url'], '/agent/jobs/1/image?variant=preview')
        self.assertEqual(detail['result_url'], '/agent/jobs/1/image')
        self.assertIsNone(detail['reference_url'])

    def test_preview_is_small_and_original_is_unmodified(self):
        for variant, bound in (('thumb',320),('preview',960)):
            body, mime, _ = creation_media.read(1,1,variant)
            self.assertEqual(mime, 'image/webp')
            with Image.open(BytesIO(body)) as image:
                self.assertLessEqual(max(image.size), bound)
            self.assertLess(len(body), len(self.original))
        self.assertEqual(creation_media.read(1,1)[0], self.original)

    def test_cached_private_result_cannot_be_read_by_another_user(self):
        creation_media.read(1,1,'thumb')
        with self.assertRaises(HTTPException) as denied:
            creation_media.read(2,1,'thumb')
        self.assertEqual(denied.exception.status_code,404)

    def test_cached_preview_does_not_bypass_expiry(self):
        creation_media.read(1,1,'thumb')
        with patch.object(creation_media.time,'time',return_value=self.now+creation_media._CREATIVE_RESULT_TTL_SEC+1):
            with self.assertRaises(HTTPException) as expired:
                creation_media.read(1,1,'thumb')
        self.assertEqual(expired.exception.status_code,410)

    def test_http_owner_check_happens_before_304(self):
        from app.api.routes.photo_agent import router
        from app.api.deps import require_user
        from app.models.schemas import AuthUser
        app=FastAPI(); app.include_router(router)
        app.dependency_overrides[require_user]=lambda: AuthUser(1,'test','test','test')
        with TestClient(app) as client:
            response=client.get('/agent/jobs/1/image?variant=thumb')
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.headers['cache-control'],'private, no-cache')
            etag=response.headers['etag']
            self.assertEqual(client.get('/agent/jobs/1/image?variant=thumb',headers={'If-None-Match':etag}).status_code,304)
            app.dependency_overrides[require_user]=lambda: AuthUser(2,'other','other','test')
            self.assertEqual(client.get('/agent/jobs/1/image?variant=thumb',headers={'If-None-Match':etag}).status_code,404)
            app.dependency_overrides.clear()
            self.assertEqual(client.get('/agent/jobs/1/image?variant=thumb').status_code,401)

    def test_missing_file_is_not_reported_as_expired(self):
        with closing(database.open_db()) as conn, conn:
            conn.execute("UPDATE community_creative_jobs SET result_storage_key='' WHERE id=1")
        self.assertEqual(read_creation(1,1)['media_status'],'missing')
        with self.assertRaises(HTTPException) as missing:
            creation_media.read(1,1)
        self.assertEqual(missing.exception.status_code,404)

    def test_successful_text_guide_has_text_without_fake_missing_image(self):
        with closing(database.open_db()) as conn, conn:
            conn.execute('UPDATE community_creative_jobs SET job_type=?,result_meta=? WHERE id=1',
                         ('remake_guide','{"pose_hint":"稍侧身","framing_hint":"保留头顶空间"}'))
        detail=read_creation(1,1)
        self.assertEqual(detail['result_kind'],'text')
        self.assertEqual(detail['media_status'],'not_applicable')
        self.assertIsNone(detail['result_url'])
        self.assertIn('动作：稍侧身',detail['text_result'])

    def running(self):
        with closing(database.open_db()) as conn, conn:
            conn.execute("UPDATE community_creative_jobs SET status='running',attempt_token='test',lease_expires_at=? WHERE id=1",(self.now+600,))

    def test_input_snapshots_survive_payload_clearing_and_are_idempotent(self):
        self.running()
        creation_assets.capture(1,'test',self.encoded,[self.encoded,self.encoded])
        creation_assets.capture(1,'test',self.encoded,[self.encoded,self.encoded])
        with closing(database.open_db()) as conn, conn:
            conn.execute("UPDATE community_creative_jobs SET status='success',request_payload='{}' WHERE id=1")
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM creative_job_assets').fetchone()[0],3)
        detail=read_creation(1,1)
        self.assertEqual(set(detail['input_previews']),{'scene','person_a','person_b'})
        self.assertEqual(creation_media.read(1,1,'original','scene')[0],self.original)
        with self.assertRaises(HTTPException):
            creation_assets.asset_row(2,1,'scene')

    def test_snapshot_capture_is_fenced_before_upload(self):
        self.running()
        with patch.object(creation_assets._OBJECT_STORAGE,'store_image') as upload:
            with self.assertRaises(Exception):
                creation_assets.capture(1,'wrong-token',self.encoded,[self.encoded])
        upload.assert_not_called()

    def test_expired_inputs_keep_registry_when_storage_deletion_fails(self):
        self.running()
        creation_assets.capture(1,'test',self.encoded,[self.encoded])
        with closing(database.open_db()) as conn, conn:
            conn.execute("UPDATE community_creative_jobs SET status='failed' WHERE id=1")
            conn.execute('UPDATE creative_job_assets SET expires_at=0')
        with patch.object(creation_assets._OBJECT_STORAGE,'delete_object',return_value=False):
            creation_assets.cleanup_expired()
        with closing(database.open_db()) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM creative_job_assets').fetchone()[0],2)
        creation_assets.cleanup_expired()
        with closing(database.open_db()) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM creative_job_assets').fetchone()[0],0)

    def test_additive_schema_is_idempotent_and_preserves_job(self):
        with closing(database.open_db()) as conn:
            before=tuple(conn.execute('SELECT * FROM community_creative_jobs WHERE id=1').fetchone())
        database.ensure_db(); database.ensure_db()
        with closing(database.open_db()) as conn:
            self.assertEqual(tuple(conn.execute('SELECT * FROM community_creative_jobs WHERE id=1').fetchone()),before)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_confirmed_policy_rejection_is_not_uncertain_or_retryable(self):
        self.running(); generation_recovery.restore(1,'test'); generation_recovery.dispatched(1,'test')
        retry,code=generation_recovery.failure_policy(1,'test',False,'image_output_policy')
        self.assertFalse(retry); self.assertEqual(code,'image_output_policy')


class GuidanceAndDiagnosticsTests(unittest.TestCase):
    def decision(self, **changes):
        return {'state':'adjust','observation':'人物完整，光线均匀','instruction':'稍微侧身，显得更自然',
                'action_type':'subject_pose','issue_level':'minor','certainty':'clear',**changes}

    def test_useful_minor_tip_is_optional_while_camera_remains_ready(self):
        events=decision_events(self.decision(optional_value='useful'))
        self.assertEqual(events[0]['state'],'ready')
        self.assertEqual(events[0]['optional_instruction'],'稍微侧身，显得更自然')
        self.assertFalse(events[0]['needs_visual_recheck'])
        self.assertIn('可以拍',events[2]['text'])
        self.assertIsNone(events[1]['target_point_norm'])

    def test_low_value_or_uncertain_suggestions_do_not_become_instructions(self):
        for changes in ({'optional_value':'none'}, {'certainty':'uncertain','optional_value':'useful'}):
            events=decision_events(self.decision(**changes))
            self.assertEqual(events[0]['optional_instruction'],'')

    def test_important_issue_keeps_one_primary_action(self):
        events=decision_events(self.decision(issue_level='important',optional_instruction='另一个动作',optional_value='useful'))
        self.assertEqual(events[0]['state'],'adjust')
        self.assertEqual(events[0]['optional_instruction'],'')
        self.assertEqual(events[2]['text'],'稍微侧身，显得更自然')

    def test_refine_intent_is_in_provider_prompt(self):
        prompt=_build_prompt('portrait',{'guidance_intent':'refine'})
        self.assertIn('refine',prompt)
        self.assertIn('optional_instruction',prompt)

    def test_output_policy_is_not_parameter_error_and_not_retried(self):
        code,message,retry=rejection(400,'OutputImageSensitiveContentDetected.PolicyViolation','may be related to copyright restrictions')
        self.assertEqual(code,'image_output_policy'); self.assertFalse(retry)
        self.assertIn('可能涉及版权',message)
        self.assertEqual(rejection(400,'InvalidParameter.Image')[0],'image_request_invalid')
        self.assertEqual(rejection(400,'UnrecognizedCode')[0],'image_provider_http')

    def test_generic_policy_does_not_invent_a_copyright_reason(self):
        code,message,_=rejection(400,'OutputImageSensitiveContentDetected.PolicyViolation')
        self.assertEqual(code,'image_output_policy')
        self.assertNotIn('版权',message)

    def test_legacy_failure_display_corrects_reason_without_losing_request_id(self):
        code,message=public_failure('image_request_invalid','OutputImageSensitiveContentDetected.PolicyViolation 请求编号 example-123')
        self.assertEqual(code,'image_output_policy')
        self.assertIn('example-123',message)
        self.assertNotIn('参数',message)


if __name__=='__main__': unittest.main()
