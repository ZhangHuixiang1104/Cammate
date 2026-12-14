"""Ownership, retry and cancellation regressions. No paid provider is used."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import threading
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

# Never let optional vision-library imports install packages during regression.
os.environ["YOLO_AUTOINSTALL"] = "false"
import test_server_repairs as fixtures

from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.core import database
from app.agent_app import create_agent_app
from app.api.deps import require_user
from app.models.schemas import AuthUser, CommunityComposeResponse
from app.services.community import jobs, job_store, job_results, worker
from app.services.community.job_policy import _CreativeJobLeaseLostError
from app.services.photo_agent.runtime import AgentRuntime
from app.services.photo_agent.config import AgentSettings


class AgentHardeningTests(unittest.TestCase):
    setUp = fixtures.ServerRepairTests.setUp
    job = fixtures.ServerRepairTests.job
    row = fixtures.ServerRepairTests.row
    update_job = fixtures.ServerRepairTests.update_job

    def claim(self, job_id, owner):
        value = job_store._claim_specific_creative_job(job_id, owner)
        self.assertIsNotNone(value)
        return value[3]

    def success(self, job_id, token):
        return job_results._mark_job_success(
            job_id,
            "request",
            "test",
            "test",
            "ready",
            self.image,
            self.image,
            [],
            attempt_token=token,
        )

    def test_old_attempt_cannot_renew_change_progress_fail_cancel_or_finish_new_owner(
        self,
    ):
        jid = self.job()
        old = self.claim(jid, "A")
        self.update_job(jid, status="queued")
        new = self.claim(jid, "B")
        self.assertNotEqual(old, new)
        self.assertFalse(job_store._touch_job_heartbeat(jid, attempt_token=old))
        self.assertFalse(job_store._update_job_progress(jid, 99, attempt_token=old))
        self.assertFalse(
            job_store._mark_job_failed(jid, "old failure", attempt_token=old)
        )
        self.assertFalse(
            job_store._finalize_running_job_canceled(jid, attempt_token=old)
        )
        worker._handle_job_failure(jid, "old failure", True, attempt_token=old)
        with self.assertRaises(_CreativeJobLeaseLostError):
            self.success(jid, old)
        self.assertEqual(self.row(jid)["status"], "running")
        self.assertEqual(self.row(jid)["attempt_token"], new)
        self.assertTrue(self.success(jid, new))
        self.assertEqual(self.row(jid)["status"], "success")
        self.assertTrue(jobs.get_creative_job(2, jid).composed_image_base64)

    def test_expired_attempt_cannot_resurrect_lease_or_store_result(self):
        jid = self.job()
        token = self.claim(jid, "A")
        self.update_job(jid, lease_expires_at=1)
        self.assertFalse(job_store._touch_job_heartbeat(jid, attempt_token=token))
        self.assertFalse(job_store._update_job_progress(jid, 70, attempt_token=token))
        with self.assertRaises(_CreativeJobLeaseLostError):
            self.success(jid, token)
        self.assertEqual(self.row(jid)["status"], "running")

    def test_database_fallback_claim_also_issues_attempt_token(self):
        jid = self.job()
        claimed = job_store._claim_next_creative_job(worker_name="fallback")
        self.assertEqual(claimed[0], jid)
        self.assertEqual(self.row(jid)["attempt_token"], claimed[3])
        self.assertTrue(job_store._touch_job_heartbeat(jid, attempt_token=claimed[3]))

    def test_parallel_manual_retries_have_only_one_winner(self):
        jid = self.job()
        self.update_job(jid, status="failed", finished_at=int(time.time()))
        barrier = threading.Barrier(2)

        def retry():
            barrier.wait()
            try:
                return jobs.retry_creative_job(2, jid).status
            except HTTPException as exc:
                return exc.status_code

        with patch.object(jobs, "_enqueue_creative_job") as enqueue, patch.object(
            jobs, "_delete_job_artifacts"
        ) as delete:
            with ThreadPoolExecutor(2) as executor:
                result = list(executor.map(lambda _: retry(), range(2)))
        self.assertCountEqual(result, ["queued", 409])
        self.assertEqual(enqueue.call_count, 1)
        self.assertFalse(delete.call_args.kwargs["include_legacy_directory"])

    def test_recovery_rechecks_renewed_lease_before_rescheduling(self):
        jid = self.job()
        token = self.claim(jid, "A")
        self.update_job(jid, lease_expires_at=1, max_retries=1)
        actual_open = worker.open_db

        class Cursor:
            def __init__(self, inner):
                self.inner = inner

            def fetchall(inner):
                rows = inner.inner.fetchall()
                with closing(database.open_db()) as conn, conn:
                    conn.execute(
                        "UPDATE community_creative_jobs SET lease_expires_at=? WHERE id=?",
                        (int(time.time()) + 300, jid),
                    )
                return rows

        class Connection:
            def __init__(self, inner):
                self.inner = inner

            def execute(self, sql, args=()):
                result = self.inner.execute(sql, args)
                return Cursor(result) if "SELECT id, retry_count" in sql else result

            def __getattr__(self, name):
                return getattr(self.inner, name)

        with patch.object(
            worker, "open_db", side_effect=lambda: Connection(actual_open())
        ), patch.object(worker, "_enqueue_creative_job") as enqueue:
            worker._recover_stale_running_jobs()
        self.assertEqual(self.row(jid)["status"], "running")
        self.assertEqual(self.row(jid)["attempt_token"], token)
        enqueue.assert_not_called()

    def test_worker_passes_attempt_through_full_success_and_failure_paths(self):
        jid = self.job()
        result = CommunityComposeResponse(
            composed_image_base64=self.image,
            provider="test",
            model="test",
            implementation_status="ready",
            compare_input_base64=self.image,
            placeholder_notes=[],
        )
        with patch.object(
            worker, "_compose_core", new=AsyncMock(return_value=result)
        ) as generate:
            worker._process_creative_job(jid)
        token = generate.call_args.kwargs["attempt_token"]
        self.assertTrue(token)
        self.assertEqual(self.row(jid)["status"], "success")
        failed = self.job()
        with patch.object(
            worker,
            "_compose_core",
            new=AsyncMock(side_effect=HTTPException(400, "invalid input")),
        ):
            worker._process_creative_job(failed)
        self.assertEqual(self.row(failed)["status"], "failed")
        self.assertEqual(self.row(failed)["error_code"], "request_invalid")

    def test_public_run_endpoint_is_durable_cancellable_and_capacity_limited(self):
        model = Mock()
        stopped = threading.Event()

        async def slow(*args, **kwargs):
            try:
                await asyncio.sleep(10)
                return {"content": "unexpected completion"}
            except asyncio.CancelledError:
                stopped.set()
                raise

        model.complete = AsyncMock(side_effect=slow)
        app = create_agent_app(
            AgentRuntime(
                AgentSettings(workers=1, max_pending=1), model_factory=lambda: model
            )
        )
        app.dependency_overrides[require_user] = lambda: AuthUser(
            2, "u2@test.invalid", "tester", "test"
        )
        body = {"goal": "test cancellation", "image_base64": self.image}
        with TestClient(app) as client:
            created = client.post("/agent/runs", json=body)
            self.assertEqual(created.status_code, 202, created.text)
            rid = created.json()["run_id"]
            self.assertIsNotNone(created.json()["conversation_id"])
            self.assertEqual(client.post("/agent/runs", json=body).status_code, 429)
            for _ in range(200):
                if model.complete.await_count:
                    break
                time.sleep(0.01)
            self.assertEqual(model.complete.await_count, 1)
            self.assertEqual(
                client.post(f"/agent/runs/{rid}/cancel", json={}).status_code, 200
            )
            self.assertTrue(stopped.wait(3), "the model await was not cancelled")
            for _ in range(150):
                if (
                    model.complete.await_args is not None
                    and client.get(f"/agent/runs/{rid}").json()["status"] == "canceled"
                ):
                    break
                time.sleep(0.01)
            self.assertEqual(
                client.get(f"/agent/runs/{rid}").json()["status"], "canceled"
            )
            self.assertIn("event: done", client.get(f"/agent/runs/{rid}/events").text)

        # Release the test app/HTTP exception frames before Windows removes the
        # temporary SQLite file. A connection cycle may survive the first GC.
        import gc
        del client, app
        gc.collect()

    def test_auth_blocking_service_runs_off_the_event_loop_thread(self):
        from fastapi import FastAPI
        from app.api.routes.auth import router
        from app.models.schemas import AuthResponse, UserView

        seen = []
        app = FastAPI()
        app.include_router(router)

        @app.get("/loop-thread")
        async def current():
            return {"thread": threading.get_ident()}

        def login(_):
            seen.append(threading.get_ident())
            return AuthResponse(
                user=UserView(id=1, email="u@test.invalid", nickname="test"),
                bearer_token="test",
                expires_in_sec=30,
            )

        with TestClient(app) as client, patch(
            "app.api.routes.auth.auth_service.login", side_effect=login
        ):
            loop = client.get("/loop-thread").json()["thread"]
            self.assertEqual(
                client.post(
                    "/auth/login",
                    json={"email": "u@test.invalid", "password": "password123"},
                ).status_code,
                200,
            )
        self.assertNotEqual(seen[0], loop)


if __name__ == "__main__":
    unittest.main()
