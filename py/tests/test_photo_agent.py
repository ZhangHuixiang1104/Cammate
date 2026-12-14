from __future__ import annotations

import asyncio
import base64
import gc
import importlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import tempfile
import time
import unittest
import httpx
from unittest.mock import AsyncMock, Mock, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from app.core import database
from app.core.config import SETTINGS
from app.models.photo_agent import AgentInput
from app.models.schemas import AuthUser
from app.services.photo_agent import service, store
from app.services.photo_agent.client import ToolCallClient, AgentModelError
from app.services.photo_agent.tools import PhotoTools
from app.api.routes.photo_agent import router
from app.api.deps import require_user


def image():
    stream = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(stream, "PNG")
    return base64.b64encode(stream.getvalue()).decode("ascii")


def call(name, args, number=1):
    return {
        "id": f"call-{number}",
        "type": "function",
        "function": {
            "name": name,
            "arguments": json.dumps(args, ensure_ascii=False),
        },
    }


PLAN = {
    "title": "海边人像融合",
    "reference_post_id": 10,
    "rationale": "参考图具有适合人物融合的海边场景",
    "steps": ["保持主体清晰", "使用参考图的人物布局"],
}


class OfflineTools(PhotoTools):
    async def _analyze(self):
        return {"scene": "portrait", "events": [{"type": "ui", "text": "主体清晰"}]}

    async def _references(self, args):
        return [{"post_id": 10, "scene_type": "portrait", "caption": "海边人像"}]


class PhotoAgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Existing creative services load local vision modules. Replace the
        # detector boundary; these tests never run inference or cloud requests.
        with patch("app.vision.subject_fusion.HybridSceneDetector"):
            cls.jobs = importlib.import_module("app.services.community.jobs")
        cls.community_modules = [
            module
            for name, module in list(__import__("sys").modules.items())
            if name.startswith("app.services.community") and module is not None
        ]

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(gc.collect)
        root = Path(self.temp.name)
        settings = replace(
            SETTINGS,
            db_path=root / "test.db",
            community_upload_dir=root / "uploads",
            community_creative_result_dir=root / "results",
        )
        for module in [database, *self.community_modules]:
            if hasattr(module, "SETTINGS"):
                p = patch.object(module, "SETTINGS", settings)
                p.start()
                self.addCleanup(p.stop)
        database.ensure_db()
        with closing(database.open_db()) as conn, conn:
            for user_id in (1, 2):
                conn.execute(
                    "INSERT INTO users(id,email,password_hash,password_salt,nickname,created_at) VALUES (?,?,?,?,?,?)",
                    (user_id, f"u{user_id}@example.test", "hash", "salt", "tester", 1),
                )
            conn.execute(
                """INSERT INTO community_posts(id,user_id,image_path,scene_type,place_tag,rating,created_at)
                         VALUES (10,1,'','portrait','海边',5,1)"""
            )
        self.req = AgentInput(
            goal="把我放进海边参考图，先给我方案", image_base64=image()
        )

    def run_draft(self):
        model = Mock()
        model.complete = AsyncMock(
            side_effect=[
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        call("analyze_photo", {}),
                        call("search_references", {}, 2),
                    ],
                },
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [call("propose_creation_plan", PLAN, 3)],
                },
                {"role": "assistant", "content": "请确认此方案。"},
            ]
        )
        result = asyncio.run(
            service.run_agent(
                1, self.req, model=model, tools=OfflineTools(1, self.req, b"unused")
            )
        )
        return result, model

    def test_real_tool_loop_saves_draft_without_creating_job(self):
        result, model = self.run_draft()
        self.assertEqual(result.status, "awaiting_confirmation")
        self.assertEqual(result.plan.reference_post_id, 10)
        self.assertEqual(len(result.steps), 3)
        self.assertEqual(model.complete.await_count, 3)
        history = model.complete.await_args_list[2].args[0]
        self.assertTrue(any(x["role"] == "tool" for x in history))
        with closing(database.open_db()) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM community_creative_jobs").fetchone()[
                    0
                ],
                0,
            )
        self.assertNotIn(self.req.image_base64, result.model_dump_json())
        self.assertEqual(store.view_run(1, result.run_id).plan.title, PLAN["title"])

    def test_unknown_tool_and_fabricated_reference_are_not_executed(self):
        tools = OfflineTools(1, self.req, b"unused")
        with self.assertRaises(ValueError):
            asyncio.run(tools.call("create_compose_job", {}))
        asyncio.run(tools.call("analyze_photo", {}))
        with self.assertRaises(ValueError):
            asyncio.run(tools.call("propose_creation_plan", PLAN))
        with self.assertRaises(Exception):
            asyncio.run(tools.call("search_references", {"user_id": 2}))

    def test_photo_analysis_is_cached_in_one_run(self):
        tools = OfflineTools(1, self.req, b"unused")
        with patch.object(
            tools, "_analyze", new=AsyncMock(return_value={"scene": "portrait"})
        ) as fn:
            asyncio.run(tools.call("analyze_photo", {}))
            asyncio.run(tools.call("analyze_photo", {}))
            self.assertEqual(fn.await_count, 1)

    def test_step_limit_stops_repeated_tools(self):
        model = Mock()
        model.complete = AsyncMock(
            return_value={"role": "assistant", "tool_calls": [call("unknown", {})]}
        )
        with patch.object(service, "MAX_MODEL_ROUNDS", 2):
            result = asyncio.run(
                service.run_agent(
                    1, self.req, model=model, tools=OfflineTools(1, self.req, b"unused")
                )
            )
        self.assertEqual(result.status, "failed")
        self.assertEqual(model.complete.await_count, 2)
        self.assertEqual(store.read_run(1, result.run_id)["image_base64"], "")

    def test_total_timeout_records_failure(self):
        async def slow(*args):
            await asyncio.sleep(10)

        model = Mock()
        model.complete = slow
        with patch.object(service, "TOTAL_TIMEOUT_SECONDS", 0.01):
            result = asyncio.run(
                service.run_agent(
                    1, self.req, model=model, tools=OfflineTools(1, self.req, b"unused")
                )
            )
        self.assertEqual(result.status, "failed")

    def test_confirmation_is_owned_and_idempotent(self):
        draft, _ = self.run_draft()
        with self.assertRaises(HTTPException) as error:
            service.confirm_plan(2, draft.run_id)
        self.assertEqual(error.exception.status_code, 404)
        with patch.object(self.jobs, "_enqueue_creative_job") as enqueue:
            first = service.confirm_plan(1, draft.run_id)
            second = service.confirm_plan(1, draft.run_id)
            self.assertEqual(first.job_id, second.job_id)
            enqueue.assert_called_once_with(first.job_id)
        self.assertEqual(store.view_run(1, draft.run_id).status, "submitted")

    def test_concurrent_confirmation_creates_one_task(self):
        draft, _ = self.run_draft()
        with patch.object(self.jobs, "_enqueue_creative_job"):
            with ThreadPoolExecutor(max_workers=2) as pool:
                ids = list(
                    pool.map(
                        lambda _: service.confirm_plan(1, draft.run_id).job_id, range(2)
                    )
                )
        self.assertEqual(ids[0], ids[1])
        with closing(database.open_db()) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM community_creative_jobs").fetchone()[
                    0
                ],
                1,
            )

    def test_crash_after_creation_recovers_existing_job(self):
        draft, _ = self.run_draft()
        with patch.object(self.jobs, "_enqueue_creative_job"), patch.object(
            store, "mark_submitted", side_effect=RuntimeError("interrupted")
        ):
            with self.assertRaises(RuntimeError):
                service.confirm_plan(1, draft.run_id)
        with patch.object(self.jobs, "_enqueue_creative_job") as enqueue:
            result = service.confirm_plan(1, draft.run_id)
            enqueue.assert_not_called()
        self.assertEqual(result.job_id, store.existing_job(1, draft.run_id))

    def test_expired_plan_is_not_submitted(self):
        draft, _ = self.run_draft()
        with closing(database.open_db()) as conn, conn:
            conn.execute(
                "UPDATE photo_agent_runs SET expires_at = 1 WHERE id = ?",
                (draft.run_id,),
            )
        with self.assertRaises(HTTPException) as error:
            service.confirm_plan(1, draft.run_id)
        self.assertEqual(error.exception.status_code, 410)
        self.assertEqual(store.read_run(1, draft.run_id)["image_base64"], "")

    def test_http_auth_explicit_confirmation_and_plan_tampering(self):
        app = FastAPI()
        app.include_router(router)
        client = TestClient(app)
        self.assertEqual(client.get("/agent/runs/nope").status_code, 401)
        app.dependency_overrides[require_user] = lambda: AuthUser(
            1, "u1@example.test", "tester", "test"
        )
        self.assertEqual(
            client.post("/agent/runs/nope/confirm", json={}).status_code, 422
        )
        self.assertEqual(
            client.post(
                "/agent/runs/nope/confirm", json={"confirmed": False}
            ).status_code,
            422,
        )
        self.assertEqual(
            client.post(
                "/agent/runs/nope/confirm",
                json={"confirmed": True, "reference_post_id": 20},
            ).status_code,
            422,
        )
        draft, _ = self.run_draft()
        response = client.get(f"/agent/runs/{draft.run_id}")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("image_base64", response.json())

    def test_invalid_image_does_not_create_run(self):
        with self.assertRaises(HTTPException):
            asyncio.run(
                service.run_agent(
                    1, AgentInput(goal="test", image_base64="not-an-image-at-all")
                )
            )
        with closing(database.open_db()) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM photo_agent_runs").fetchone()[0], 0
            )

    def test_http_creation_and_confirmation_reuse_existing_job_contract(self):
        from app.agent_app import create_agent_app
        from app.services.photo_agent.runtime import AgentRuntime

        model = Mock()
        model.complete = AsyncMock(
            side_effect=[
                {
                    "role": "assistant",
                    "tool_calls": [
                        call("analyze_photo", {}),
                        call("search_references", {}, 2),
                    ],
                },
                {
                    "role": "assistant",
                    "tool_calls": [call("propose_creation_plan", PLAN, 3)],
                },
                {"role": "assistant", "content": "请确认方案"},
            ]
        )
        app = create_agent_app(
            AgentRuntime(
                model_factory=lambda: model,
                tools_factory=lambda uid, req: OfflineTools(uid, req, b"unused"),
            )
        )
        app.dependency_overrides[require_user] = lambda: AuthUser(
            1, "u1@example.test", "tester", "test"
        )
        with TestClient(app) as client, patch.object(
            service, "ToolCallClient", return_value=model
        ), patch.object(service, "PhotoTools", OfflineTools):
            response = client.post("/agent/runs", json=self.req.model_dump())
            self.assertEqual(response.status_code, 202)
            run_id = response.json()["run_id"]
            client.get(f"/agent/runs/{run_id}/events")
            self.assertEqual(
                client.get(f"/agent/runs/{run_id}").json()["status"],
                "awaiting_confirmation",
            )
            with patch.object(self.jobs, "_enqueue_creative_job"):
                response = client.post(
                    f"/agent/runs/{run_id}/confirm", json={"confirmed": True}
                )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["job_type"], "compose")
            self.assertEqual(response.json()["status"], "queued")

    def test_override_destination_does_not_inherit_vision_key(self):
        with patch.dict(
            "os.environ",
            {
                "PHOTO_AGENT_API_URL": "https://different.example.test/chat/completions",
                "PHOTO_AGENT_API_KEY": "",
                "PHOTO_AGENT_MODEL": "test",
                "ARK_API_KEY": "private",
            },
        ):
            with self.assertRaises(AgentModelError):
                ToolCallClient()

    def test_model_adapter_sends_tool_schema_and_keeps_tool_call_history(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [call("analyze_photo", {})],
                                "reasoning_content": "private reasoning",
                            }
                        }
                    ]
                },
            )

        async_client = httpx.AsyncClient
        with patch.dict(
            "os.environ",
            {
                "PHOTO_AGENT_API_URL": "https://model.example.test/chat/completions",
                "PHOTO_AGENT_API_KEY": "test-key",
                "PHOTO_AGENT_MODEL": "test-model",
            },
        ):
            client = ToolCallClient()
        with patch(
            "app.services.photo_agent.client.httpx.AsyncClient",
            side_effect=lambda **kwargs: async_client(
                transport=httpx.MockTransport(handler), **kwargs
            ),
        ):
            message = asyncio.run(
                client.complete(
                    [{"role": "user", "content": "test"}], [{"type": "function"}]
                )
            )
        payload = json.loads(requests[0].content)
        self.assertEqual(payload["tools"], [{"type": "function"}])
        self.assertEqual(message["tool_calls"][0]["function"]["name"], "analyze_photo")
        self.assertEqual(requests[0].headers["Authorization"], "Bearer test-key")
        self.assertEqual(message["reasoning_content"], "private reasoning")

    def test_migration_preserves_existing_rows_and_is_repeatable(self):
        database.ensure_db()
        with closing(database.open_db()) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM users").fetchone()[0], 2
            )
            self.assertIn(
                "agent_run_id",
                {
                    row["name"]
                    for row in conn.execute(
                        "PRAGMA table_info(community_creative_jobs)"
                    )
                },
            )


if __name__ == "__main__":
    unittest.main()
