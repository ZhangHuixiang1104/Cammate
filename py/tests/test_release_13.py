"""Fault injection and retrieval/cache contracts; no paid model requests."""

import asyncio
from contextlib import closing
import json
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

from app.core import database
from app.models.schemas import CommunityComposeRequest, CommunityComposeResponse
from app.services.photo_agent.tools import PhotoTools
from app.services.photo_agent.reference_catalog import search_references
from app.services.photo_agent import analysis_cache
import test_photo_agent as fixtures


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.PhotoAgentTests.setUpClass.__func__(cls)
        from app.services.community import generation_recovery, worker
        cls.recovery, cls.worker = generation_recovery, worker
        # Include modules loaded after the shared test fixture was initialized.
        cls.community_modules += [generation_recovery, worker]

    def setUp(self):
        fixtures.PhotoAgentTests.setUp(self)
        from app.services.community import job_store
        redis = patch.object(job_store, "_REDIS_QUEUE", Mock())
        redis.start()
        self.addCleanup(redis.stop)

    def test_analysis_reused_across_turns_but_not_owners_or_versions(self):
        analyze = AsyncMock(return_value={"scene": "portrait"})

        async def run():
            first = PhotoTools(1, self.req, b"same-photo")
            second = PhotoTools(1, self.req, b"same-photo")
            with patch.object(first, "_analyze", analyze), patch.object(second, "_analyze", analyze):
                await first.call("analyze_photo", {})
                await second.call("analyze_photo", {})
            self.assertEqual(analyze.await_count, 1)
            await analysis_cache.get_or_analyze(2, b"same-photo", analyze)
            await analysis_cache.get_or_analyze(1, b"new-photo", analyze)
            with patch.object(analysis_cache, "VERSION", "updated-contract"):
                await analysis_cache.get_or_analyze(1, b"same-photo", analyze)
            self.assertEqual(analyze.await_count, 4)
        asyncio.run(run())

    def test_concurrent_analysis_singleflight_and_failure_not_cached(self):
        async def analyze():
            await asyncio.sleep(.05)
            return {"scene": "portrait"}
        fn = AsyncMock(side_effect=analyze)

        async def run():
            await asyncio.gather(*(analysis_cache.get_or_analyze(1, b"parallel", fn) for _ in range(3)))
            self.assertEqual(fn.await_count, 1)
            fail = AsyncMock(side_effect=RuntimeError("vision unavailable"))
            with self.assertRaises(RuntimeError):
                await analysis_cache.get_or_analyze(1, b"failed", fail)
            await analysis_cache.get_or_analyze(1, b"failed", fn)
            self.assertEqual(fn.await_count, 2)
        asyncio.run(run())

    def test_cache_expiry_forces_fresh_analysis(self):
        fn = AsyncMock(return_value={"scene": "portrait"})
        asyncio.run(analysis_cache.get_or_analyze(1, b"photo", fn))
        with closing(database.open_db()) as conn, conn:
            conn.execute("UPDATE photo_analysis_cache SET expires_at=1")
        asyncio.run(analysis_cache.get_or_analyze(1, b"photo", fn))
        self.assertEqual(fn.await_count, 2)

    def _job(self):
        req = CommunityComposeRequest(reference_post_id=10, person_image_base64=fixtures.image(), require_cloud=True)
        with patch.object(self.jobs, "_enqueue_creative_job"):
            job = self.jobs.create_compose_job(1, req)
        token = "owned-attempt"
        with closing(database.open_db()) as conn, conn:
            conn.execute("UPDATE community_creative_jobs SET status='running',attempt_token=?,lease_expires_at=? WHERE id=?",
                         (token, int(time.time()) + 120, job.job_id))
        return job.job_id, req, token

    def test_save_failure_retries_save_without_regenerating(self):
        job_id, req, token = self._job()
        response = CommunityComposeResponse(composed_image_base64=fixtures.image(),
            provider="test", model="model", implementation_status="ready", placeholder_notes=[])

        async def generate(*args, **kwargs):
            self.recovery.dispatched(job_id, token)
            return response

        with patch.object(self.worker, "_claim_next_creative_job", return_value=(job_id, "compose", req.model_dump(), token)), \
             patch.object(self.worker, "_compose_core", new=AsyncMock(side_effect=generate)) as cloud, \
             patch.object(self.worker, "_mark_job_success", side_effect=[RuntimeError("database busy"), True]) as save, \
             patch.object(self.worker, "_enqueue_creative_job"):
            self.worker._process_creative_job(job_id)
            with closing(database.open_db()) as conn, conn:
                row = conn.execute("SELECT status,error_code FROM community_creative_jobs WHERE id=?", (job_id,)).fetchone()
                self.assertEqual(row["status"], "queued")
                self.assertEqual(row["error_code"], "result_persistence_failed")
                conn.execute("UPDATE community_creative_jobs SET status='running',attempt_token=?,lease_expires_at=? WHERE id=?",
                             (token, int(time.time()) + 120, job_id))
            self.worker._process_creative_job(job_id)
            self.assertEqual(cloud.await_count, 1)
            self.assertEqual(save.call_count, 2)

    def test_timeout_after_dispatch_blocks_auto_and_manual_regeneration(self):
        job_id, req, token = self._job()

        async def uncertain(*args, **kwargs):
            self.recovery.dispatched(job_id, token)
            raise TimeoutError("response lost")

        with patch.object(self.worker, "_claim_next_creative_job", return_value=(job_id, "compose", req.model_dump(), token)), \
             patch.object(self.worker, "_compose_core", new=AsyncMock(side_effect=uncertain)), \
             patch.object(self.worker, "_enqueue_creative_job") as enqueue:
            self.worker._process_creative_job(job_id)
            enqueue.assert_not_called()
        with closing(database.open_db()) as conn:
            row = conn.execute("SELECT status,error_code FROM community_creative_jobs WHERE id=?", (job_id,)).fetchone()
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["error_code"], "image_outcome_unknown")
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as exc:
            self.jobs.retry_creative_job(1, job_id)
        self.assertEqual(exc.exception.status_code, 409)

    def test_crashed_worker_cannot_resubmit_or_overwrite_new_owner(self):
        job_id, _, token = self._job()
        self.recovery.restore(job_id, token)
        self.recovery.dispatched(job_id, token)
        with closing(database.open_db()) as conn, conn:
            conn.execute("UPDATE community_creative_jobs SET attempt_token='new-owner' WHERE id=?", (job_id,))
        from providers.image_errors import ImageGenerationError
        from app.services.community.job_policy import _CreativeJobLeaseLostError
        with self.assertRaises(ImageGenerationError):
            self.recovery.restore(job_id, "new-owner")
        with self.assertRaises(_CreativeJobLeaseLostError):
            self.recovery.checkpoint(job_id, token, {})

    def test_reference_search_never_treats_food_rating_as_portrait_relevance(self):
        with closing(database.open_db()) as conn, conn:
            conn.execute("UPDATE community_posts SET scene_type='food'")
        refs = search_references(database.SETTINGS.db_path, "portrait", "海边", 4)
        self.assertEqual(refs["items"], [])
        self.assertTrue(refs["empty_reason"])

    def test_checkpoint_recovers_crash_before_ledger_commit_and_cleans_up(self):
        job_id, _, token = self._job()
        self.recovery.restore(job_id, token)
        self.recovery.dispatched(job_id, token)
        data = {"composed_image_base64": fixtures.image(), "provider": "test"}
        self.recovery.checkpoint(job_id, token, data)
        with closing(database.open_db()) as conn, conn:
            conn.execute("UPDATE creative_generation_operations SET phase='dispatched' WHERE job_id=?", (job_id,))
        self.assertEqual(self.recovery.restore(job_id, token), data)
        with closing(database.open_db()) as conn, conn:
            row = conn.execute("SELECT * FROM creative_generation_operations WHERE job_id=?", (job_id,)).fetchone()
            path = self.recovery._path(job_id, row["operation_id"])
            self.assertTrue(path.is_file())
            self.recovery.cleanup(conn, job_id)
        self.assertFalse(path.exists())

    def test_explicit_rate_limit_allows_retry_but_unknown_outcome_does_not(self):
        job_id, _, token = self._job()
        self.recovery.restore(job_id, token)
        self.recovery.dispatched(job_id, token)
        self.assertEqual(self.recovery.failure_policy(job_id, token, True, "image_rate_limited"),
                         (True, "image_rate_limited"))
        self.assertIsNone(self.recovery.restore(job_id, token))
        self.recovery.dispatched(job_id, token)
        self.assertEqual(self.recovery.failure_policy(job_id, token, True, "image_outcome_unknown"),
                         (False, "image_outcome_unknown"))

    def test_corrupt_checkpoint_is_not_a_reason_to_regenerate(self):
        job_id, _, token = self._job()
        self.recovery.restore(job_id, token)
        self.recovery.dispatched(job_id, token)
        self.recovery.checkpoint(job_id, token, {"provider": "test"})
        with closing(database.open_db()) as conn:
            row = conn.execute("SELECT * FROM creative_generation_operations WHERE job_id=?", (job_id,)).fetchone()
        self.recovery._path(job_id, row["operation_id"]).write_text("broken", encoding="utf-8")
        self.assertEqual(self.recovery.failure_policy(job_id, token, True, "save_failed"),
                         (False, "image_outcome_unknown"))

    def test_reference_place_fallback_is_explicit_and_quality_separate(self):
        result = search_references(database.SETTINGS.db_path, "portrait", "街角", 4)
        item = result["items"][0]
        self.assertTrue(result["fallback"])
        self.assertEqual(item["quality_score"], 1)
        self.assertEqual(item["relevance_score"], .7)
        self.assertEqual(item["match_level"], "scene_only")
        with patch.dict("os.environ", {"PHOTO_AGENT_TOOL_TRANSPORT": "local"}), \
             patch("app.core.config.SETTINGS", database.SETTINGS):
            tools = PhotoTools(1, self.req, b"photo")
            result_local = asyncio.run(tools.call("search_references", {"place_tag": "街角"}))
        self.assertEqual(result_local["items"], result["items"])


if __name__ == "__main__":
    unittest.main()
