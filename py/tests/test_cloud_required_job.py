import asyncio
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image
from app.models.schemas import CommunityComposeRequest
from providers.image_errors import ImageGenerationError
import test_photo_agent as fixtures


class CloudRequiredJobTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.PhotoAgentTests.setUpClass.__func__(cls)

    def setUp(self):
        fixtures.PhotoAgentTests.setUp(self)

    def test_required_cloud_flag_and_confirmed_prompt_are_durable(self):
        req = CommunityComposeRequest(
            reference_post_id=10,
            person_image_base64=fixtures.image(),
            require_cloud=True,
            creative_prompt="确认后使用柔和侧光",
        )
        with patch.object(self.jobs, "_enqueue_creative_job"):
            job = self.jobs.create_compose_job(1, req, agent_run_id="confirmed-run")
        import json
        from app.core.database import open_db

        with closing(open_db()) as conn:
            row = conn.execute(
                "SELECT request_payload FROM community_creative_jobs WHERE id=?",
                (job.job_id,),
            ).fetchone()
        payload = json.loads(row["request_payload"])
        self.assertTrue(payload["require_cloud"])
        self.assertEqual(payload["creative_prompt"], req.creative_prompt)

    def test_missing_cloud_configuration_cannot_return_placeholder(self):
        from app.services.community import composition

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ref.jpg"
            Image.new("RGB", (32, 32), "red").save(path)
            provider = Mock()
            provider.api_key = ""
            req = CommunityComposeRequest(
                reference_post_id=10,
                person_image_base64=fixtures.image(),
                require_cloud=True,
            )
            with (
                patch.object(
                    composition,
                    "resolve_scene",
                    return_value=(fixtures.image(), "portrait", "海边"),
                ),
                patch.object(
                    composition, "DoubaoImageEditProvider", return_value=provider
                ),
            ):
                with self.assertRaises(ImageGenerationError) as e:
                    asyncio.run(composition._compose_core(req))
            self.assertEqual(e.exception.code, "image_configuration")
            self.assertFalse(e.exception.retryable)

    def test_uploaded_scene_is_private_durable_and_retryable_without_a_post(self):
        import json,time
        from app.core.database import open_db
        req=CommunityComposeRequest(person_image_base64=fixtures.image(),reference_image_base64=fixtures.image())
        with closing(open_db()) as conn:
            before=conn.execute("SELECT COUNT(*) FROM community_posts").fetchone()[0]
        with patch.object(self.jobs,"_enqueue_creative_job"):
            job=self.jobs.create_compose_job(1,req)
            with closing(open_db()) as conn,conn:
                row=conn.execute("SELECT reference_post_id,request_payload FROM community_creative_jobs WHERE id=?",(job.job_id,)).fetchone()
                self.assertIsNone(row["reference_post_id"])
                self.assertTrue(json.loads(row["request_payload"])["reference_image_base64"])
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM community_posts").fetchone()[0],before)
                conn.execute("UPDATE community_creative_jobs SET status='failed',finished_at=? WHERE id=?",(int(time.time()),job.job_id))
            retried=self.jobs.retry_creative_job(1,job.job_id)
            self.assertEqual(retried.status,"queued")

    def test_invalid_uploaded_scene_creates_no_job(self):
        from fastapi import HTTPException
        req=CommunityComposeRequest(person_image_base64=fixtures.image(),reference_image_base64="not-image-at-all-000000")
        with patch.object(self.jobs,"_enqueue_creative_job") as enqueue:
            with self.assertRaises(HTTPException):self.jobs.create_compose_job(1,req)
        enqueue.assert_not_called()

    def test_retry_route_checks_owner_and_preserves_cloud_requirement(self):
        import json
        import time
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.api.deps import require_user
        from app.api.routes.photo_agent import router
        from app.models.schemas import AuthUser
        from app.core.database import open_db

        request = CommunityComposeRequest(
            reference_post_id=10,
            person_image_base64=fixtures.image(),
            require_cloud=True,
            creative_prompt="已确认的创作方案",
        )
        with patch.object(self.jobs, "_enqueue_creative_job") as enqueue:
            job = self.jobs.create_compose_job(1, request, agent_run_id="retry-run")
            with closing(open_db()) as conn, conn:
                conn.execute(
                    "UPDATE community_creative_jobs SET status='failed', finished_at=? WHERE id=?",
                    (int(time.time()), job.job_id),
                )
            app = FastAPI()
            app.include_router(router)

            def user(uid):
                return AuthUser(
                    id=uid,
                    email=f"u{uid}@example.test",
                    nickname="tester",
                    token="test-token",
                )

            app.dependency_overrides[require_user] = lambda: user(2)
            with TestClient(app) as client:
                self.assertEqual(
                    client.post(f"/agent/jobs/{job.job_id}/retry").status_code, 404
                )
                app.dependency_overrides[require_user] = lambda: user(1)
                response = client.post(f"/agent/jobs/{job.job_id}/retry")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["status"], "queued")
                self.assertEqual(
                    client.post(f"/agent/jobs/{job.job_id}/retry").status_code, 409
                )
            self.assertEqual(
                enqueue.call_count, 2
            )  # creation plus one authorized retry
        with closing(open_db()) as conn:
            row = conn.execute(
                "SELECT request_payload FROM community_creative_jobs WHERE id=?",
                (job.job_id,),
            ).fetchone()
        self.assertTrue(json.loads(row["request_payload"])["require_cloud"])
        self.assertEqual(
            json.loads(row["request_payload"])["creative_prompt"],
            request.creative_prompt,
        )


if __name__ == "__main__":
    unittest.main()
