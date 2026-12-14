"""The UI may load only explicitly packaged assets; no arbitrary filesystem access."""
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.routes.photo_agent import router


class UiAssetsTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.client = TestClient(app)

    def test_modular_ui_assets_and_csp(self):
        page = self.client.get('/agent/ui')
        self.assertEqual(page.status_code, 200)
        self.assertIn("script-src 'self'", page.headers['content-security-policy'])
        self.assertIn("style-src 'self'", page.headers['content-security-policy'])
        for asset in ['agent.css', 'agent.js', 'tokens.css', 'layout.css', 'conversation.css',
                      'plan.css', 'composer.css', 'history.css', 'layout.js', 'view-dom.js',
                      'view-conversation.js', 'view-plan.js', 'view-task.js', 'view-answer.js', 'answer.css']:
            with self.subTest(asset=asset):
                result = self.client.get('/agent/assets/' + asset)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.headers['x-content-type-options'], 'nosniff')
                self.assertIn('text/css' if asset.endswith('.css') else 'javascript', result.headers['content-type'])

    def test_unknown_or_private_assets_are_not_served(self):
        for asset in ['.env.local', 'database.py', 'agent.html', 'secret.css', '..%2f.env.local']:
            with self.subTest(asset=asset):
                self.assertEqual(self.client.get('/agent/assets/' + asset).status_code, 404)


if __name__ == '__main__':
    unittest.main()
