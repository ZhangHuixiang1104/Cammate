"""Original-image API contracts and non-destructive migration; no paid calls."""
import asyncio
import base64
import io
import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import httpx
from PIL import Image
from pydantic import ValidationError
from app.core.creative_scene_migration import allow_uploaded_scenes
from app.models.schemas import CommunityComposeRequest, CommunityCocreateComposeRequest
from app.services.community import composition
from providers.image_edit_provider import DoubaoImageEditProvider, RetouchResult
from providers.image_errors import ImageGenerationError
from providers.composition_prompts import build_composition_prompt


def image(color, size=(64,48), fmt="JPEG"):
    out=io.BytesIO();Image.new("RGB",size,color).save(out,fmt)
    return base64.b64encode(out.getvalue()).decode("ascii")


class CloudCompositionTests(unittest.TestCase):
    def setUp(self):
        self.person=image("red");self.second=image("blue")
        self.scene=image("green",(96,64));self.output=image("yellow",(128,80),"PNG")

    def test_single_and_pair_both_use_original_inputs_even_for_legacy_clients(self):
        p=SimpleNamespace(api_key="test",compose=AsyncMock(return_value=RetouchResult(self.output,"seedream","unit")))
        single=CommunityComposeRequest(person_image_base64=self.person,reference_image_base64=self.scene,require_cloud=False)
        pair=CommunityCocreateComposeRequest(person_a_image_base64=self.person,person_b_image_base64=self.second,reference_image_base64=self.scene)
        with patch.object(composition,"DoubaoImageEditProvider",return_value=p):
            first=asyncio.run(composition._compose_core(single));second=asyncio.run(composition._cocreate_core(pair))
        self.assertEqual(p.compose.await_count,2)
        self.assertEqual(p.compose.await_args_list[0].kwargs["person_images"],[self.person])
        self.assertEqual(p.compose.await_args_list[1].kwargs["person_images"],[self.person,self.second])
        self.assertEqual(p.compose.await_args_list[1].kwargs["scene_image"],self.scene)
        self.assertEqual(first.composed_image_base64,self.output)
        self.assertEqual(second.composed_image_base64,self.output)
        self.assertEqual(first.compare_input_base64,self.person)

    def test_cloud_failure_never_becomes_a_local_success(self):
        p=SimpleNamespace(api_key="test",compose=AsyncMock(side_effect=ImageGenerationError("unknown",code="image_outcome_unknown",retryable=False)))
        req=CommunityComposeRequest(person_image_base64=self.person,reference_image_base64=self.scene,require_cloud=False)
        with patch.object(composition,"DoubaoImageEditProvider",return_value=p):
            with self.assertRaises(ImageGenerationError):asyncio.run(composition._compose_core(req))
        self.assertEqual(p.compose.await_count,1)

    def test_empty_key_fails_both_modes_without_a_preview(self):
        p=SimpleNamespace(api_key="",compose=AsyncMock())
        cases=[(composition._compose_core,CommunityComposeRequest(person_image_base64=self.person,reference_image_base64=self.scene)),
               (composition._cocreate_core,CommunityCocreateComposeRequest(person_a_image_base64=self.person,person_b_image_base64=self.second,reference_image_base64=self.scene))]
        with patch.object(composition,"DoubaoImageEditProvider",return_value=p):
            for fn,req in cases:
                with self.assertRaises(ImageGenerationError) as error:asyncio.run(fn(req))
                self.assertEqual(error.exception.code,"image_configuration")
        p.compose.assert_not_awaited()

    def test_missing_and_ambiguous_scenes_fail_validation(self):
        for values in ({},{"reference_post_id":12,"reference_image_base64":self.scene}):
            with self.assertRaises(ValidationError):CommunityComposeRequest(person_image_base64=self.person,**values)

    def test_real_http_adapter_sends_two_or_three_originals_and_preserves_cloud_output(self):
        original=httpx.AsyncClient;calls=[]
        def handler(request):
            calls.append(json.loads(request.content))
            return httpx.Response(200,json={"data":[{"b64_json":self.output}]})
        with patch("providers.image_edit_provider.load_runtime_env"),patch.dict("os.environ",{
            "UNIT_IMAGE_API_URL":"https://unit.invalid/images/generations","UNIT_IMAGE_API_KEY":"test",
            "UNIT_IMAGE_MODEL":"unit","UNIT_IMAGE_RESPONSE_FORMAT":"b64_json"}),patch(
            "providers.image_edit_provider.httpx.AsyncClient",side_effect=lambda **kw:original(transport=httpx.MockTransport(handler),**kw)):
            p=DoubaoImageEditProvider(config_prefix="UNIT_IMAGE")
            for people in ([self.person],[self.person,self.second]):
                result=asyncio.run(p.compose(people,self.scene,build_composition_prompt(len(people))))
                self.assertEqual(result.image_base64,self.output)
                self.assertEqual(calls[-1]["image"],["data:image/jpeg;base64,"+v for v in [*people,self.scene]])
                self.assertIn(f"图{len(people)+1}是目标场景",calls[-1]["prompt"])
                self.assertNotIn("Blend intensity",calls[-1]["prompt"])
                self.assertNotIn("Do not add or remove people",calls[-1]["prompt"])
        self.assertEqual(len(calls),2)

    def test_data_url_result_is_unwrapped_without_changing_image_bytes(self):
        value="data:image/png;base64,"+self.output
        p=DoubaoImageEditProvider.__new__(DoubaoImageEditProvider)
        self.assertEqual(base64.b64decode(p._normalize_base64_image(value)),base64.b64decode(self.output))


class SceneMigrationTests(unittest.TestCase):
    def database(self):
        c=sqlite3.connect(":memory:");c.row_factory=sqlite3.Row;c.execute("PRAGMA foreign_keys=ON")
        c.executescript('''CREATE TABLE community_posts(id INTEGER PRIMARY KEY); INSERT INTO community_posts VALUES(1);
          CREATE TABLE community_creative_jobs(id INTEGER PRIMARY KEY AUTOINCREMENT,reference_post_id INTEGER NOT NULL REFERENCES community_posts(id),agent_run_id TEXT,status TEXT);
          CREATE UNIQUE INDEX job_agent ON community_creative_jobs(agent_run_id);
          CREATE TABLE community_creative_job_events(id INTEGER PRIMARY KEY,job_id INTEGER REFERENCES community_creative_jobs(id) ON DELETE CASCADE);
          INSERT INTO community_creative_jobs VALUES(7,1,'keep','success'); INSERT INTO community_creative_job_events VALUES(1,7);
          INSERT INTO community_creative_jobs VALUES(100,1,'deleted','success'); DELETE FROM community_creative_jobs WHERE id=100;
          CREATE VIEW jobs_view AS SELECT id,status FROM community_creative_jobs;
          CREATE TABLE audit(message TEXT);
          CREATE TRIGGER job_audit AFTER INSERT ON community_creative_jobs BEGIN INSERT INTO audit VALUES('new job'); END;
        ''')
        self.addCleanup(c.close)
        return c

    def test_rows_events_index_view_trigger_and_sequence_survive(self):
        c=self.database();before=tuple(c.execute("SELECT * FROM community_creative_jobs").fetchone())
        allow_uploaded_scenes(c)
        self.assertEqual(tuple(c.execute("SELECT * FROM community_creative_jobs").fetchone()),before)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM community_creative_job_events").fetchone()[0],1)
        self.assertEqual(c.execute("SELECT status FROM jobs_view").fetchone()[0],"success")
        self.assertEqual(c.execute("PRAGMA foreign_keys").fetchone()[0],1)
        self.assertFalse(c.execute("PRAGMA foreign_key_check").fetchall())
        cur=c.execute("INSERT INTO community_creative_jobs(reference_post_id,agent_run_id,status) VALUES(NULL,'upload','queued')")
        self.assertEqual(cur.lastrowid,101)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM audit").fetchone()[0],1)
        with self.assertRaises(sqlite3.IntegrityError):c.execute("INSERT INTO community_creative_jobs(reference_post_id,agent_run_id,status) VALUES(NULL,'upload','queued')")
        c.execute("DELETE FROM community_creative_jobs WHERE id=7")
        self.assertEqual(c.execute("SELECT COUNT(*) FROM community_creative_job_events").fetchone()[0],0)
        allow_uploaded_scenes(c)

    def test_failure_rolls_back_schema_rows_and_foreign_key_setting(self):
        c=self.database();ddl=c.execute("SELECT sql FROM sqlite_schema WHERE name='community_creative_jobs'").fetchone()[0]
        c.execute("CREATE TABLE community_creative_jobs_v18(x)")
        with self.assertRaises(sqlite3.OperationalError):allow_uploaded_scenes(c)
        self.assertEqual(c.execute("SELECT sql FROM sqlite_schema WHERE name='community_creative_jobs'").fetchone()[0],ddl)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM community_creative_jobs").fetchone()[0],1)
        self.assertEqual(c.execute("PRAGMA foreign_keys").fetchone()[0],1)


if __name__=="__main__":unittest.main()
