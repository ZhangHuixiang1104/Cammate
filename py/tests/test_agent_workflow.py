"""Durable Agent lifecycle tests. All images, accounts and DBs are isolated."""

import asyncio
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.agent_app import create_agent_app
from app.api.deps import require_user
from app.core import database
from app.models.photo_agent import TurnInput
from app.models.schemas import AuthUser
from app.services.photo_agent import conversations, store, service
from app.services.photo_agent.config import AgentSettings
from app.services.photo_agent.runtime import AgentRuntime
from app.services.photo_agent.knowledge import search
import test_photo_agent as fixtures
from test_photo_agent import OfflineTools, PLAN, call, image


def scripted_model():
    client = Mock()
    client.complete = AsyncMock(
        side_effect=[
            {
                "tool_calls": [
                    call("analyze_photo", {}),
                    call("search_references", {}, 2),
                ]
            },
            {"tool_calls": [call("propose_creation_plan", PLAN, 3)]},
            {"content": "请确认方案，尚未创建图片。"},
        ]
    )
    return client


class AgentWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.PhotoAgentTests.setUpClass.__func__(cls)

    def setUp(self):
        fixtures.PhotoAgentTests.setUp(self)
        self.settings = AgentSettings()
        self.cid = conversations.create(1, "海边摄影")["id"]

    def submit(self, reqid="request-0001", goal="分析并给出方案", photo=None):
        return conversations.submit(
            1,
            self.cid,
            TurnInput(goal=goal, image_base64=photo or image(), request_id=reqid),
            self.settings,
        )

    def test_idempotent_admission_and_request_conflict(self):
        a = self.submit()
        b = self.submit()
        self.assertEqual(a.run_id, b.run_id)
        with self.assertRaises(HTTPException) as e:
            self.submit(goal="不同目标")
        self.assertEqual(e.exception.status_code, 409)
        with self.assertRaises(HTTPException):
            self.submit("request-0002")
        with self.assertRaises(HTTPException):
            conversations.read(2, self.cid)

    def test_queue_capacity_is_enforced_across_conversations(self):
        self.submit()
        c2 = conversations.create(1, "another")["id"]
        with self.assertRaises(HTTPException) as e:
            conversations.submit(
                1,
                c2,
                TurnInput(goal="test", image_base64=image(), request_id="request-0002"),
                replace(self.settings, max_pending=1),
            )
        self.assertEqual(e.exception.status_code, 429)

    def test_concurrent_claim_has_one_winner(self):
        self.submit()
        with ThreadPoolExecutor(2) as pool:
            rows = list(
                pool.map(lambda _: conversations.claim(self.settings), range(2))
            )
        self.assertEqual(sum(r is not None for r in rows), 1)

    def test_lease_recovery_fences_stale_completion(self):
        run = self.submit()
        claimed = conversations.claim(self.settings)
        with closing(database.open_db()) as conn, conn:
            conn.execute(
                "UPDATE photo_agent_runs SET lease_expires_at=1 WHERE id=?",
                (run.run_id,),
            )
        self.assertEqual(conversations.recover(), 1)
        self.assertFalse(
            conversations.finish(
                1,
                run.run_id,
                claimed["claim_token"],
                status="completed",
                message="stale",
                steps=[],
                history=[],
            )
        )
        self.assertEqual(store.view_run(1, run.run_id).error_code, "interrupted")
        self.assertEqual(conversations.events(1, run.run_id, 0)[-1]["type"], "done")

    def test_cancellation_fences_results_and_hides_photo(self):
        run = self.submit()
        row = conversations.claim(self.settings)
        conversations.cancel(1, run.run_id)
        self.assertFalse(conversations.active(run.run_id, row["claim_token"]))
        self.assertFalse(
            conversations.emit(
                run.run_id, row["claim_token"], "answer", {"text": "late"}
            )
        )
        self.assertEqual(store.read_run(1, run.run_id)["image_base64"], "")
        self.assertEqual(store.view_run(1, run.run_id).status, "canceled")

    def test_history_rehydrates_whole_tool_turns_and_new_plan_supersedes_old(self):
        run = self.submit()
        row = conversations.claim(self.settings)
        client = scripted_model()
        result = asyncio.run(
            service.run_agent(
                1,
                self.req,
                claimed=row,
                model=client,
                tools=OfflineTools(1, self.req, b"x"),
            )
        )
        self.assertEqual(result.status, "awaiting_confirmation")
        follow = conversations.submit(
            1,
            self.cid,
            TurnInput(goal="换个地点", request_id="request-0002"),
            self.settings,
        )
        history = conversations.context(1, self.cid, follow.run_id, self.settings)
        self.assertEqual(history[0]["role"], "user")
        self.assertEqual(sum(x["role"] == "tool" for x in history), 3)
        with self.assertRaises(HTTPException) as e:
            service.confirm_plan(1, run.run_id)
        self.assertEqual(e.exception.status_code, 409)
        conversations.cancel(1, follow.run_id)

    def test_history_character_budget_does_not_split_tool_pairs(self):
        run = self.submit()
        row = conversations.claim(self.settings)
        conversations.finish(
            1,
            run.run_id,
            row["claim_token"],
            status="completed",
            message="ok",
            steps=[],
            history=[{"role": "user", "content": "x" * 500}],
        )
        self.assertEqual(
            conversations.context(
                1, self.cid, "new", replace(self.settings, history_chars=20)
            ),
            [],
        )

    def test_confirmation_reservation_blocks_followup_until_release(self):
        run = self.submit()
        row = conversations.claim(self.settings)
        asyncio.run(
            service.run_agent(
                1,
                self.req,
                claimed=row,
                model=scripted_model(),
                tools=OfflineTools(1, self.req, b"x"),
            )
        )
        store.reserve_confirmation(1, run.run_id)
        with self.assertRaises(HTTPException):
            self.submit("request-0002")
        store.release_confirmation(1, run.run_id)
        self.assertEqual(store.view_run(1, run.run_id).status, "awaiting_confirmation")

    def test_expired_photo_is_not_reused_for_text_only_advice(self):
        with closing(database.open_db()) as conn, conn:
            conn.execute("UPDATE photo_agent_conversations SET image_base64='old',image_expires_at=1 WHERE id=?", (self.cid,))
        run = conversations.submit(1, self.cid, TurnInput(goal="继续聊拍法", request_id="request-0001"), self.settings)
        self.assertEqual(store.read_run(1, run.run_id)["image_base64"], "")
        self.assertFalse(conversations.read(1, self.cid)["has_photo"])

    def test_local_retrieval_returns_citable_sources_and_no_fabricated_hits(self):
        hits = search("室内人像偏暗补光")["items"]
        self.assertTrue(hits)
        self.assertEqual(hits[0]["source_id"], "photo-guide-1")
        self.assertEqual(search("zzzxnonexistent123")["items"], [])

    def test_http_runtime_sse_resume_confirmation_and_second_turn(self):
        clients = []

        def factory():
            c = scripted_model()
            clients.append(c)
            return c

        runtime = AgentRuntime(
            model_factory=factory,
            tools_factory=lambda uid, req: OfflineTools(uid, req, b"x"),
        )
        app = create_agent_app(runtime)
        app.dependency_overrides[require_user] = lambda: AuthUser(
            1, "u1@example.test", "tester", "test"
        )
        with TestClient(app) as client:
            self.assertEqual(client.get("/agent/ui").status_code, 200)
            self.assertEqual(client.get("/agent/assets/agent.js").status_code, 200)
            self.assertEqual(client.get("/agent/assets/agent.css").status_code, 200)
            self.assertEqual(
                client.get("/agent/assets/not-allowed.txt").status_code, 404
            )
            self.assertNotIn(
                "unsafe-inline",
                client.get("/agent/ui").headers["content-security-policy"],
            )
            c = client.post("/agent/conversations", json={"title": "海边"})
            cid = c.json()["id"]
            response = client.post(
                f"/agent/conversations/{cid}/messages",
                json={
                    "goal": "给我方案",
                    "image_base64": image(),
                    "request_id": "request-1000",
                },
            )
            self.assertEqual(response.status_code, 202, response.text)
            rid = response.json()["run_id"]
            stream = client.get(f"/agent/runs/{rid}/events")
            self.assertIn("text/event-stream", stream.headers["content-type"])
            self.assertIn("event: tool_started", stream.text)
            self.assertIn("event: done", stream.text)
            ids = [int(s[4:]) for s in stream.text.splitlines() if s.startswith("id: ")]
            self.assertEqual(ids, sorted(set(ids)))
            resumed = client.get(
                f"/agent/runs/{rid}/events", headers={"Last-Event-ID": str(ids[-2])}
            )
            self.assertNotIn("event: tool_started", resumed.text)
            self.assertIn("event: done", resumed.text)
            data = client.get(f"/agent/runs/{rid}").json()
            self.assertEqual(data["status"], "awaiting_confirmation")
            self.assertNotIn("image_base64", json.dumps(data))
            self.assertNotIn("reasoning_content", stream.text)
            with patch.object(self.jobs, "_enqueue_creative_job"):
                a = client.post(f"/agent/runs/{rid}/confirm", json={"confirmed": True})
                b = client.post(f"/agent/runs/{rid}/confirm", json={"confirmed": True})
            self.assertEqual(a.status_code, 200, a.text)
            self.assertEqual(a.json()["job_id"], b.json()["job_id"])
            follow = client.post(
                f"/agent/conversations/{cid}/messages",
                json={"goal": "换成夜景", "request_id": "request-1001"},
            )
            self.assertEqual(follow.status_code, 202, follow.text)
            client.get(f"/agent/runs/{follow.json()['run_id']}/events")
            self.assertTrue(
                any(
                    m.get("role") == "tool"
                    for m in clients[-1].complete.await_args_list[0].args[0]
                )
            )
            app.dependency_overrides[require_user] = lambda: AuthUser(
                2, "u2@example.test", "other", "test"
            )
            self.assertEqual(client.get(f"/agent/runs/{rid}/events").status_code, 404)

    def test_repeated_call_id_fails_safely(self):
        run = self.submit()
        row = conversations.claim(self.settings)
        model = Mock()
        model.complete = AsyncMock(
            return_value={"tool_calls": [call("analyze_photo", {})]}
        )
        result = asyncio.run(
            service.run_agent(
                1,
                self.req,
                claimed=row,
                model=model,
                tools=OfflineTools(1, self.req, b"x"),
            )
        )
        self.assertEqual(result.status, "failed")
        self.assertEqual(
            len(conversations.context(1, self.cid, "another", self.settings)), 0
        )

    def test_tool_timeout_releases_run_and_records_terminal_events(self):
        run = self.submit()
        row = conversations.claim(self.settings)
        tools = OfflineTools(1, self.req, b"x")

        async def slow():
            await asyncio.sleep(2)
            return {}

        tools._analyze = slow
        settings = replace(self.settings, tool_timeout=0.01)
        result = asyncio.run(
            service.run_agent(
                1,
                self.req,
                claimed=row,
                model=scripted_model(),
                tools=tools,
                settings=settings,
            )
        )
        self.assertEqual(result.error_code, "timeout")
        self.assertEqual(conversations.events(1, run.run_id, 0)[-1]["type"], "done")

    def test_invalid_tool_arguments_can_be_corrected_by_model(self):
        run = self.submit()
        row = conversations.claim(self.settings)
        model = Mock()
        model.complete = AsyncMock(
            side_effect=[
                {"tool_calls": [call("search_references", {"user_id": 2})]},
                {"content": "无法使用该参数，先提供一般拍摄建议。"},
            ]
        )
        result = asyncio.run(
            service.run_agent(
                1,
                self.req,
                claimed=row,
                model=model,
                tools=OfflineTools(1, self.req, b"x"),
            )
        )
        self.assertEqual(result.status, "completed")
        self.assertFalse(result.steps[0]["ok"])
        self.assertEqual(result.steps[0]["arguments"], {})

    def test_runtime_cancel_does_not_kill_worker(self):
        async def check():
            async def slow(*args):
                await asyncio.sleep(10)

            client = Mock()
            client.complete = slow
            runtime = AgentRuntime(
                replace(self.settings, workers=1),
                model_factory=lambda: client,
                tools_factory=lambda uid, req: OfflineTools(uid, req, b"x"),
            )
            run = self.submit()
            await runtime.start()
            try:
                for _ in range(100):
                    if store.view_run(1, run.run_id).status == "running":
                        break
                    await asyncio.sleep(0.02)
                conversations.cancel(1, run.run_id)
                await asyncio.sleep(0.7)
                self.assertFalse(runtime.workers[0].done())
                self.assertEqual(store.view_run(1, run.run_id).status, "canceled")
            finally:
                await runtime.stop()

        asyncio.run(check())


if __name__ == "__main__":
    unittest.main()
