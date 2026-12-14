"""Reference workflows and deletion races use real SQLite/files with offline model doubles."""

import asyncio, base64, json, time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch, AsyncMock
import unittest
from fastapi import HTTPException, FastAPI
from fastapi.testclient import TestClient
import test_creation_upgrade_111 as base_media
from app.core import database
from app.services.community import (
    creation_deletion,
    creation_media,
    creation_assets,
    generation_recovery,
)
from app.services.community.creation_queries import list_creations
from app.services.community.creation_details import read_creation
from app.services.community.jobs import get_creative_job
from app.services.reference_library import media, store, planner
from app.services.reference_library.models import ReferenceUpload, PlanRequest, CompareRequest
from app.services.photo_agent.config import AgentSettings
from app.services.photo_agent import conversations, service
from app.models.photo_agent import TurnInput, AgentInput, CreationPlan

PLAN = {
    "name": "自然人像",
    "effect": "突出人物",
    "direction": "从人物前侧方观察",
    "phone_height": "接近眼睛高度",
    "framing": "保留头顶空间",
    "pose": "肩膀稍侧",
    "conditions": "先确认侧方有站立空间",
    "steps": ["取景", "观察光线"],
}
ANALYSIS = {
    "scene": "portrait",
    "subject_description": "人物",
    "composition": "环境人像",
    "lighting": "自然光",
    "suggestions": ["保留环境"],
    "uncertainties": ["无法确定焦距"],
}


class ReferenceWorkflowTests(unittest.TestCase):
    def setUp(self):
        base_media.CreationUpgradeTests.setUp(self)
        guard = patch.object(media, "SETTINGS", self.settings)
        guard.start()
        self.addCleanup(guard.stop)

    def test_removed_photo_is_not_silently_inherited_by_the_next_turn(self):
        convo = conversations.create(1, "摄影")
        first = conversations.submit(
            1,
            convo["id"],
            TurnInput(goal="看看照片", image_base64=self.encoded, request_id="attach-first"),
            AgentSettings(),
        )
        with closing(database.open_db()) as conn, conn:
            conn.execute(
                "UPDATE photo_agent_runs SET status='completed' WHERE id=?", (first.run_id,)
            )
        next_turn = conversations.submit(
            1,
            convo["id"],
            TurnInput(goal="直接聊拍法", clear_photo=True, request_id="attach-clear"),
            AgentSettings(),
        )
        with closing(database.open_db()) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT image_base64 FROM photo_agent_runs WHERE id=?", (next_turn.run_id,)
                ).fetchone()[0],
                "",
            )
        self.assertFalse(conversations.read(1, convo["id"])["has_photo"])

    def test_cached_reference_cannot_bypass_ownership_or_deletion(self):
        ref = self.reference()
        first = media.read(1, ref, "thumb")
        with patch.object(
            media._OBJECT_STORAGE,
            "load_base64",
            side_effect=AssertionError("cache should be reused"),
        ):
            self.assertEqual(media.read(1, ref, "thumb"), first)
            with self.assertRaises(HTTPException):
                media.read(2, ref, "thumb")
        store.delete(1, ref)
        with self.assertRaises(HTTPException):
            media.read(1, ref, "thumb")
        media.cleanup_deleted()
        self.assertEqual(
            list(
                (self.settings.community_creative_result_dir / ".reference-previews").glob("*.webp")
            ),
            [],
        )

    def test_failed_database_commit_compensates_uploaded_reference(self):
        original_open = media.open_db
        calls = 0

        class CommitFailure:
            def __init__(self, connection):
                self.connection = connection

            def __getattr__(self, key):
                return getattr(self.connection, key)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.connection.rollback()
                raise RuntimeError("simulated commit failure")

        def open_once():
            nonlocal calls
            calls += 1
            connection = original_open()
            return CommitFailure(connection) if calls == 2 else connection

        with patch.object(media, "open_db", side_effect=open_once), self.assertRaises(RuntimeError):
            self.reference()
        self.assertEqual(store.list_owned(1)["items"], [])
        self.assertEqual(list(self.settings.community_creative_result_dir.rglob("reference_*")), [])

    def reference(self, key="upload-test-1"):
        return media.upload(1, ReferenceUpload(image_base64=self.encoded, request_id=key))["id"]

    def queued(self, ref, request_id="plans-test-1", goal="自然人像"):
        return store.request_plans(1, ref, PlanRequest(goal=goal, request_id=request_id))[
            "version_id"
        ]

    def completed(self, ref):
        version = self.queued(ref)
        row = store.claim()
        store.finish(row, ANALYSIS, [PLAN, PLAN])
        return version

    def test_upload_is_private_and_duplicate_request_does_not_duplicate_files(self):
        ref = self.reference()
        again = self.reference()
        self.assertEqual(ref, again)
        with closing(database.open_db()) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM photo_references").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM community_posts").fetchone()[0], 0)
        with self.assertRaises(HTTPException):
            media.read(2, ref)
        raw, mime = media.read(1, ref, "thumb")
        self.assertTrue(raw)
        self.assertEqual(mime, "image/webp")

    def test_request_id_cannot_refer_to_changed_upload(self):
        self.reference()
        with self.assertRaises(HTTPException) as conflict:
            media.upload(
                1,
                ReferenceUpload(
                    image_base64=self.encoded, title="changed", request_id="upload-test-1"
                ),
            )
        self.assertEqual(conflict.exception.status_code, 409)

    def test_plan_requests_are_idempotent_and_bound_to_goal(self):
        ref = self.reference()
        first = self.queued(ref)
        self.assertEqual(first, self.queued(ref))
        with self.assertRaises(HTTPException):
            self.queued(ref, goal="另一个要求")
        with self.assertRaises(HTTPException):
            self.queued(ref, "plans-test-2")

    def test_two_workers_do_not_claim_one_plan_twice(self):
        ref = self.reference()
        self.queued(ref)
        with ThreadPoolExecutor(2) as pool:
            rows = list(pool.map(lambda _: store.claim(), range(2)))
        self.assertEqual(sum(row is not None for row in rows), 1)

    def test_revisions_keep_previous_success_and_reuse_observation(self):
        ref = self.reference()
        old = self.completed(ref)
        new = self.queued(ref, "plans-test-2", "只考虑室内")
        row = store.claim()
        self.assertEqual(json.loads(row["analysis_json"]), ANALYSIS)
        store.finish(row, ANALYSIS, [{**PLAN, "name": "室内"}, PLAN])
        versions = store.detail(1, ref)["versions"]
        self.assertEqual([v["id"] for v in versions], [new, old])
        self.assertEqual(versions[1]["plans"][0]["name"], "自然人像")

    def test_deleting_reference_fences_late_results_and_cleans_only_its_image(self):
        ref = self.reference()
        self.queued(ref)
        row = store.claim()
        store.delete(1, ref)
        self.assertFalse(store.active(row["id"], row["token"]))
        store.finish(row, ANALYSIS, [PLAN, PLAN])
        media.cleanup_deleted()
        self.assertEqual(store.list_owned(1)["items"], [])
        with self.assertRaises(HTTPException):
            media.read(1, ref)
        self.assertEqual(creation_media.read(1, 1)[0], self.original)

    def test_expired_worker_is_failed_without_automatic_model_resubmission(self):
        ref = self.reference()
        self.queued(ref)
        row = store.claim()
        with closing(database.open_db()) as conn, conn:
            conn.execute(
                "UPDATE reference_plan_versions SET lease_expires_at=0 WHERE id=?", (row["id"],)
            )
        self.assertIsNone(store.claim())
        self.assertEqual(store.detail(1, ref)["versions"][0]["status"], "failed")

    def test_planner_uses_cached_observation_and_validates_model_output(self):
        ref = self.reference()
        self.completed(ref)
        self.queued(ref, "plans-test-2")
        row = store.claim()
        fake = AsyncMock()
        fake.complete.return_value = {
            "content": json.dumps(
                {"plans": [PLAN, {**PLAN, "name": "环境视角", "framing": "保留更多环境空间"}]}
            )
        }
        with patch.object(planner, "ToolCallClient", return_value=fake), patch.object(
            planner, "analyze_photo", new_callable=AsyncMock
        ) as vision:
            analysis, plans = asyncio.run(planner.build(row))
            vision.assert_not_awaited()
            self.assertEqual(analysis, ANALYSIS)
            self.assertEqual(len(plans), 2)
        self.assertEqual(fake.complete.call_args.kwargs["max_output_tokens"], 2200)

    def test_private_reference_plan_is_not_a_fictitious_community_post(self):
        ref = self.reference()
        plan = CreationPlan(
            title="人物融合",
            private_reference_id=ref,
            rationale="使用自己的场景",
            steps=["保持人物特征"],
        )
        self.assertIsNone(plan.reference_post_id)
        with self.assertRaises(ValueError):
            CreationPlan(title="x", rationale="x", steps=["x"])

    def test_private_reference_confirmation_copies_scene_into_queued_job(self):
        ref = self.reference()
        run = "private-confirm"
        plan = CreationPlan(
            title="融合", private_reference_id=ref, rationale="私有场景", steps=["自然融合"]
        )
        with closing(database.open_db()) as conn, conn:
            conn.execute(
                """INSERT INTO photo_agent_runs(id,user_id,status,goal,image_base64,plan_json,expires_at,created_at,updated_at)
                VALUES(?,1,'awaiting_confirmation','融合',?,?,?,?,?)""",
                (run, self.encoded, plan.model_dump_json(), self.now + 600, self.now, self.now),
            )
        with patch("app.services.community.jobs._enqueue_creative_job", return_value=True):
            result = service.confirm_plan(1, run)
        store.delete(1, ref)
        media.cleanup_deleted()
        with closing(database.open_db()) as conn:
            row = conn.execute(
                "SELECT reference_post_id,request_payload FROM community_creative_jobs WHERE id=?",
                (result.job_id,),
            ).fetchone()
        self.assertIsNone(row["reference_post_id"])
        self.assertTrue(json.loads(row["request_payload"])["reference_image_base64"])

    def test_comparison_checks_owner_and_version_before_calling_model(self):
        ref = self.reference()
        version = self.completed(ref)
        with patch.object(planner, "ToolCallClient") as model:
            with self.assertRaises(HTTPException):
                asyncio.run(
                    planner.compare(
                        2,
                        ref,
                        CompareRequest(image_base64=self.encoded, version_id=version, plan_index=0),
                    )
                )
        model.assert_not_called()

    def test_text_only_conversation_is_admitted_and_executes_without_photo_analysis(self):
        convo = conversations.create(1, "摄影问题")
        request = TurnInput(goal="拍人像先看什么", request_id="text-test-1")
        view = conversations.submit(1, convo["id"], request, AgentSettings())
        self.assertEqual(view.status, "queued")
        row = conversations.claim(AgentSettings())
        self.assertEqual(row["image_base64"], "")
        model = AsyncMock()
        model.complete.return_value = {
            "content": json.dumps(
                {"summary": "先看人物脸上的光线，确认主体清楚，再决定构图。", "actions": []}
            )
        }
        with patch(
            "app.services.photo_agent.tools.PhotoTools._analyze", new_callable=AsyncMock
        ) as analysis:
            result = asyncio.run(
                service.run_agent(1, AgentInput(goal=request.goal), claimed=row, model=model)
            )
        analysis.assert_not_awaited()
        self.assertEqual(result.status, "completed")


class CreationDeletionTests(unittest.TestCase):
    def setUp(self):
        base_media.CreationUpgradeTests.setUp(self)
        guard = patch.object(creation_deletion, "SETTINGS", self.settings)
        guard.start()
        self.addCleanup(guard.stop)

    def test_deleted_record_is_hidden_from_all_public_read_paths(self):
        creation_media.read(1, 1, "thumb")
        creation_deletion.delete_many(1, [1])
        self.assertEqual(list_creations(1)["items"], [])
        for function in (read_creation, get_creative_job, creation_media.read):
            with self.assertRaises(HTTPException) as denied:
                function(1, 1)
            self.assertEqual(denied.exception.status_code, 404)

    def test_unauthorized_batch_does_not_partially_delete_owned_record(self):
        with closing(database.open_db()) as conn, conn:
            conn.execute(
                "INSERT INTO community_creative_jobs(id,user_id,job_type,created_at,updated_at) VALUES(2,2,'compose',0,0)"
            )
        with self.assertRaises(HTTPException):
            creation_deletion.delete_many(1, [1, 2])
        self.assertTrue(read_creation(1, 1)["result_url"])

    def test_delete_is_idempotent_and_purges_result_and_preview(self):
        creation_media.read(1, 1, "thumb")
        creation_deletion.delete_many(1, [1])
        creation_deletion.delete_many(1, [1])
        self.assertEqual(creation_deletion.purge_pending(), 1)
        self.assertEqual(list(self.settings.community_creative_result_dir.rglob("*.png")), [])
        self.assertEqual(
            list((self.settings.community_creative_result_dir / ".previews").glob("*.webp")), []
        )
        with closing(database.open_db()) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT result_storage_key FROM community_creative_jobs WHERE id=1"
                ).fetchone()[0],
                "",
            )

    def test_storage_deletion_failure_keeps_pending_cleanup(self):
        creation_deletion.delete_many(1, [1])
        with patch.object(creation_deletion._OBJECT_STORAGE, "delete_object", return_value=False):
            self.assertEqual(creation_deletion.purge_pending(), 0)
        with closing(database.open_db()) as conn:
            row = conn.execute("SELECT purged_at,last_error FROM creative_job_deletions").fetchone()
        self.assertIsNone(row["purged_at"])
        self.assertEqual(row["last_error"], "storage_cleanup_failed")

    def test_running_delete_invalidates_lease_and_waits_before_purge(self):
        with closing(database.open_db()) as conn, conn:
            conn.execute(
                "UPDATE community_creative_jobs SET status='running',attempt_token='old',lease_expires_at=? WHERE id=1",
                (self.now + 150,),
            )
        creation_deletion.delete_many(1, [1])
        with closing(database.open_db()) as conn:
            with self.assertRaises(Exception):
                generation_recovery._owned(conn, 1, "old")
        self.assertEqual(creation_deletion.purge_pending(), 0)

    def test_unknown_paid_operation_marker_survives_delete(self):
        with closing(database.open_db()) as conn, conn:
            conn.execute(
                "INSERT INTO creative_generation_operations VALUES(1,'keepid','unknown',?)",
                (self.now,),
            )
        creation_deletion.delete_many(1, [1])
        creation_deletion.purge_pending()
        with closing(database.open_db()) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT phase FROM creative_generation_operations WHERE job_id=1"
                ).fetchone()[0],
                "unknown",
            )

    def test_list_filter_is_applied_before_pagination(self):
        with closing(database.open_db()) as conn, conn:
            conn.execute(
                "INSERT INTO community_creative_jobs(id,user_id,job_type,status,created_at,updated_at) VALUES(2,1,'compose','queued',0,0)"
            )
        self.assertEqual([r["job_id"] for r in list_creations(1, status="success")["items"]], [1])
        self.assertEqual([r["job_id"] for r in list_creations(1, status="active")["items"]], [2])


if __name__ == "__main__":
    unittest.main()
