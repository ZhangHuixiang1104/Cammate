from contextlib import closing
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import base64
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from app.core import database
from app.core.config import SETTINGS
from app.services import profile_service
from app.api.routes.auth import router


class ProductProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        settings = replace(SETTINGS, db_path=root/'db.sqlite', community_upload_dir=root/'uploads')
        for module in (database, profile_service):
            p = patch.object(module, 'SETTINGS', settings); p.start(); self.addCleanup(p.stop)
        database.ensure_db()
        app = FastAPI(); app.include_router(router)
        self.client = TestClient(app); self.addCleanup(self.client.close)
        self.users = []
        for number in (1, 2):
            result = self.client.post('/auth/register', json={'email':f'{number}@example.invalid','password':'test-password','nickname':f'user{number}'})
            self.assertEqual(result.status_code,200)
            self.users.append(result.json())
        self.headers = {'Authorization':'Bearer '+self.users[0]['bearer_token']}

    def test_profile_is_persisted_and_returned_on_a_new_session(self):
        self.assertEqual(self.client.patch('/auth/me',headers=self.headers,
            json={'nickname':'摄影同学','bio':'记录日常'}).status_code,200)
        login = self.client.post('/auth/login',json={'email':'1@example.invalid','password':'test-password'}).json()
        self.assertEqual(login['user']['nickname'],'摄影同学')
        self.assertEqual(login['user']['bio'],'记录日常')
        other = self.client.get('/auth/me',headers={'Authorization':'Bearer '+self.users[1]['bearer_token']}).json()
        self.assertEqual(other['nickname'],'user2')

    def test_profile_auth_and_validation(self):
        self.assertEqual(self.client.patch('/auth/me',json={'nickname':'x'}).status_code,401)
        self.assertEqual(self.client.patch('/auth/me',headers=self.headers,json={'nickname':'   '}).status_code,422)
        self.assertEqual(self.client.patch('/auth/me',headers=self.headers,json={'id':2}).status_code,422)

    def test_avatar_is_private_normalized_and_can_be_removed(self):
        out = BytesIO(); Image.new('RGB',(800,1000),'blue').save(out,'JPEG')
        upload = self.client.post('/auth/me/avatar',headers=self.headers,
            json={'image_base64':base64.b64encode(out.getvalue()).decode()})
        self.assertEqual(upload.status_code,200)
        self.assertTrue(upload.json()['avatar_url'].startswith('/auth/me/avatar?v='))
        image = self.client.get('/auth/me/avatar',headers=self.headers)
        self.assertEqual(image.status_code,200)
        with Image.open(BytesIO(image.content)) as decoded: self.assertEqual(max(decoded.size),320)
        self.assertEqual(self.client.get('/auth/me/avatar').status_code,401)
        self.assertEqual(self.client.get('/auth/me/avatar',headers={'Authorization':'Bearer '+self.users[1]['bearer_token']}).status_code,404)
        self.assertEqual(self.client.delete('/auth/me/avatar',headers=self.headers).status_code,200)
        self.assertEqual(self.client.get('/auth/me/avatar',headers=self.headers).status_code,404)

    def test_schema_migration_preserves_existing_users(self):
        before = [user['user']['id'] for user in self.users]
        database.ensure_db(); database.ensure_db()
        with closing(database.open_db()) as conn:
            self.assertEqual([r['id'] for r in conn.execute('SELECT id FROM users ORDER BY id')], before)


if __name__ == '__main__': unittest.main()
