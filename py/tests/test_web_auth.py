"""Authentication boundaries exercised against an isolated SQLite database."""
from dataclasses import replace
from contextlib import closing
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.routes.auth import router as auth_router
from app.api.routes.photo_agent import router as agent_router
from app.api.routes.web_entry import router as web_router
from app.core import database
from app.core.config import SETTINGS
from app.services.photo_agent import conversations


class WebAuthenticationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        settings = replace(SETTINGS, db_path=Path(temp.name) / 'auth.sqlite')
        patcher = patch.object(database, 'SETTINGS', settings)
        patcher.start()
        self.addCleanup(patcher.stop)
        database.ensure_db()
        app = FastAPI()
        for router in (auth_router, agent_router, web_router):
            app.include_router(router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def register(self, email='first@example.test'):
        response = self.client.post('/auth/register', json={
            'email': email, 'password': 'valid-test-password', 'nickname': '访客'})
        self.assertEqual(response.status_code, 200)
        result = response.json()
        return result, {'Authorization': 'Bearer ' + result['bearer_token']}

    def test_root_login_page_and_script_are_available_without_private_data(self):
        response = self.client.get('/', follow_redirects=False)
        self.assertEqual(response.status_code, 307)
        self.assertEqual(response.headers['location'], '/agent/ui')
        for path in ['/agent/login', '/agent/ui', '/agent/assets/session-guard.js']:
            self.assertEqual(self.client.get(path).status_code, 200)

    def test_anonymous_and_forged_tokens_are_denied_on_private_read_write_and_stream(self):
        paths = ['/auth/me', '/agent/conversations', '/agent/conversations/not-owned',
                 '/agent/runs/not-owned', '/agent/runs/not-owned/events',
                 '/agent/conversations/not-owned/photo', '/agent/runs/not-owned/photo',
                 '/agent/jobs/1', '/agent/jobs/1/image', '/agent/creations/1']
        for headers in [{}, {'Authorization': 'Bearer forged-token'}]:
            for path in paths:
                with self.subTest(path=path, token=bool(headers)):
                    self.assertEqual(self.client.get(path, headers=headers).status_code, 401)
            self.assertEqual(self.client.post('/agent/conversations', headers=headers,
                json={'title': 'must not be saved'}).status_code, 401)
        with closing(database.open_db()) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM photo_agent_conversations').fetchone()[0], 0)

    def test_login_logout_and_expiry_are_enforced_by_server(self):
        data, headers = self.register()
        self.assertEqual(self.client.get('/auth/me', headers=headers).status_code, 200)
        self.assertEqual(self.client.post('/auth/logout', headers=headers).status_code, 200)
        self.assertEqual(self.client.get('/agent/conversations', headers=headers).status_code, 401)
        response = self.client.post('/auth/login', json={
            'email': 'first@example.test', 'password': 'valid-test-password'})
        self.assertEqual(response.status_code, 200)
        token = response.json()['bearer_token']
        with closing(database.open_db()) as conn:
            conn.execute('UPDATE sessions SET expires_at=? WHERE token=?', (int(time.time()) - 1, token))
            conn.commit()
        self.assertEqual(self.client.get('/auth/me', headers={'Authorization': 'Bearer '+token}).status_code, 401)

    def test_authenticated_user_cannot_read_other_users_conversation_or_media(self):
        owner, _ = self.register()
        other, headers = self.register('second@example.test')
        conversation = conversations.create(owner['user']['id'], 'private conversation')
        for suffix in ['', '/photo']:
            response = self.client.get('/agent/conversations/'+conversation['id']+suffix, headers=headers)
            self.assertEqual(response.status_code, 404)

    def test_invalid_password_and_duplicate_registration_do_not_create_extra_accounts(self):
        self.register()
        self.assertEqual(self.client.post('/auth/login', json={
            'email':'first@example.test', 'password':'wrong-password'}).status_code, 401)
        self.assertEqual(self.client.post('/auth/register', json={
            'email':'first@example.test', 'password':'valid-test-password'}).status_code, 409)


if __name__ == '__main__':
    unittest.main()
