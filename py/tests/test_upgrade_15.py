"""时效、模型输入结构、消息附件与作品归属的回归，不调用付费服务。"""

import asyncio
import base64
from contextlib import closing
import io
import logging
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
import numpy as np
from PIL import Image
from fastapi import HTTPException

from app.core import database
from app.models.photo_agent import TurnInput, LocationContext
from app.services.photo_agent import conversations, attachments
from app.services.photo_agent.config import AgentSettings
from app.services.photo_agent.places import PlaceTools, MapUnavailable, _RedactMapKey
from app.services.community.creation_details import read_creation
from app.vision.yunet_face_detector import YunetFaceDetector
from app.vision import runtime
import test_photo_agent as fixture
import test_server_repairs as job_fixture


class VisionTests(unittest.TestCase):
    def test_yunet_reads_score_from_column_14_not_eye_coordinate(self):
        detector=YunetFaceDetector.__new__(YunetFaceDetector)
        detector._ready=True;detector._lock=threading.Lock();detector._score_threshold=.7
        detector._detector=Mock()
        rows=np.zeros((3,15),dtype=np.float32)
        rows[:,:4]=[10,10,30,30];rows[:,4]=80;rows[:,14]=[.3,.85,float("nan")]
        detector._detector.detect.return_value=(1,rows)
        out=io.BytesIO();Image.new("RGB",(100,100)).save(out,"PNG")
        faces=detector.detect_faces(out.getvalue())
        self.assertEqual(len(faces),1)
        self.assertAlmostEqual(faces[0].confidence,.85,places=4)

    def test_inference_does_not_block_loop_and_cancel_does_not_release_busy_slot(self):
        entered,release=threading.Event(),threading.Event()
        def blocking(*args,**kwargs):
            entered.set();release.wait(2);return "done"
        async def run():
            task=asyncio.create_task(runtime.detect(b"x",factory=lambda:SimpleNamespace(detect=blocking)))
            for _ in range(100):
                if entered.is_set():break
                await asyncio.sleep(.005)
            self.assertTrue(entered.is_set())
            with self.assertRaises(runtime.VisionBusy):
                await runtime.detect(b"x")
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):await task
            with self.assertRaises(runtime.VisionBusy):await runtime.detect(b"x")
            release.set()
            for _ in range(100):
                try:
                    result=await runtime.detect(b"x",factory=lambda:SimpleNamespace(detect=lambda *a,**kw:"next"))
                    self.assertEqual(result,"next");break
                except runtime.VisionBusy:await asyncio.sleep(.005)
            else:self.fail("推理名额未释放")
        try:asyncio.run(run())
        finally:release.set()



    def test_cancel_waits_for_started_blocking_work_to_finish(self):
        from app.core.async_tasks import run_blocking
        entered,release=threading.Event(),threading.Event()
        def operation():entered.set();release.wait(2);return True
        async def run():
            task=asyncio.create_task(run_blocking(operation))
            while not entered.is_set():await asyncio.sleep(.005)
            task.cancel();await asyncio.sleep(.02)
            self.assertFalse(task.done())
            release.set()
            with self.assertRaises(asyncio.CancelledError):await task
        try:asyncio.run(run())
        finally:release.set()


    def test_same_frame_in_two_channels_shares_one_inference(self):
        entered, release=threading.Event(),threading.Event()
        calls=[]
        def operation(*args,**kwargs):
            calls.append(1);entered.set();release.wait(2);return "shared"
        factory=lambda:SimpleNamespace(detect=operation)
        async def run():
            first=asyncio.create_task(runtime.detect(b"same-frame",factory=factory))
            while not entered.is_set():await asyncio.sleep(.005)
            second=asyncio.create_task(runtime.detect(b"same-frame",factory=factory))
            await asyncio.sleep(.02);release.set()
            self.assertEqual(await first,"shared")
            self.assertEqual(await second,"shared")
            self.assertEqual(len(calls),1)
        try:asyncio.run(run())
        finally:release.set()


class AttachmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):fixture.PhotoAgentTests.setUpClass.__func__(cls)
    setUp=fixture.PhotoAgentTests.setUp

    def test_each_turn_keeps_its_own_preview_after_input_cleanup(self):
        cid=conversations.create(1,"两张图")["id"]
        first=conversations.submit(1,cid,TurnInput(goal="第一张",image_base64=self.req.image_base64,
            request_id="attachment-first"),AgentSettings())
        with closing(database.open_db()) as conn,conn:
            conn.execute("UPDATE photo_agent_runs SET status='completed',image_base64='' WHERE id=?",(first.run_id,))
        out=io.BytesIO();Image.new("RGB",(16,16),"blue").save(out,"PNG")
        second=conversations.submit(1,cid,TurnInput(goal="第二张",image_base64=base64.b64encode(out.getvalue()).decode(),
            request_id="attachment-second"),AgentSettings())
        turns=conversations.read(1,cid)["turns"]
        self.assertNotEqual(turns[0]["image_url"],turns[1]["image_url"])
        self.assertNotEqual(attachments.read(1,first.run_id),attachments.read(1,second.run_id))
        with self.assertRaises(HTTPException):attachments.read(2,first.run_id)
        with closing(database.open_db()) as conn,conn:
            conn.execute("UPDATE photo_agent_attachments SET expires_at=1 WHERE run_id=?",(first.run_id,))
        with self.assertRaises(HTTPException):attachments.read(1,first.run_id)
        self.assertIsNone(conversations.read(1,cid)["turns"][0]["image_url"])

    def test_repeated_request_id_does_not_duplicate_attachment(self):
        cid=conversations.create(1,"防重")["id"]
        req=TurnInput(goal="看图",image_base64=self.req.image_base64,request_id="same-photo-id")
        a=conversations.submit(1,cid,req,AgentSettings());b=conversations.submit(1,cid,req,AgentSettings())
        self.assertEqual(a.run_id,b.run_id)
        with closing(database.open_db()) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM photo_agent_attachments").fetchone()[0],1)


class CreationDetailsTests(unittest.TestCase):
    setUp=job_fixture.ServerRepairTests.setUp
    job=job_fixture.ServerRepairTests.job
    update_job=job_fixture.ServerRepairTests.update_job
    def test_lightweight_detail_checks_owner_and_unknown_generation_is_not_retryable(self):
        jid=self.job()
        detail=read_creation(2,jid)
        self.assertEqual(detail["status"],"queued")
        self.assertNotIn("request_payload",detail)
        self.assertNotIn("composed_image_base64",detail)
        with self.assertRaises(HTTPException):read_creation(1,jid)
        self.update_job(jid,status="failed",error_code="image_outcome_unknown")
        self.assertFalse(read_creation(2,jid)["can_retry"])
        self.update_job(jid,status="success",error_code="result_expired")
        self.assertIsNone(read_creation(2,jid)["result_url"])


class MapTests(unittest.TestCase):
    def location(self,**changes):
        data=dict(latitude=36.07,longitude=120.38,accuracy_m=100,captured_at=int(time.time()))
        data.update(changes);return LocationContext(**data)

    def test_location_validation_and_expiry(self):
        with self.assertRaises(ValueError):self.location(latitude=float("nan"))
        with self.assertRaises(ValueError):self.location(longitude=200)
        with self.assertRaises(MapUnavailable):PlaceTools(None).require_location()
        with self.assertRaises(MapUnavailable):PlaceTools(self.location(captured_at=1)).require_location()

    def test_route_requires_actual_candidate_and_uses_converted_coordinates(self):
        tools=PlaceTools(self.location())
        reply=[{"locations":"120.39,36.08"},{"pois":[{"id":"B001","name":"公园","address":"测试地址","location":"120.40,36.09","distance":"800"}]},
               {"route":{"paths":[{"distance":"1100","duration":"900"}]}}]
        async def run():
            with self.assertRaises(MapUnavailable):await tools.walking("FAKE")
            with patch("app.services.photo_agent.places.request",AsyncMock(side_effect=reply)) as api:
                found=await tools.nearby("公园")
                self.assertEqual(found["items"][0]["name"],"公园")
                route=await tools.walking("B001")
                self.assertEqual(route["duration_seconds"],900)
                self.assertEqual(api.await_args_list[1].args[1]["location"],"120.39,36.08")
                self.assertNotIn("origin=",route["navigation_url"])
        asyncio.run(run())

    def test_logs_redact_key_and_coordinates(self):
        record=logging.LogRecord("httpx",20,"",0,"GET https://restapi.amap.com/v3/x?key=SECRET&location=120.38,36.07",(),None)
        _RedactMapKey().filter(record)
        self.assertNotIn("SECRET",record.getMessage())
        self.assertNotIn("120.38",record.getMessage())


    def test_current_weather_sends_only_city_to_weather_provider(self):
        tools=PlaceTools(self.location())
        async def run():
            response=[{"locations":"120.39,36.08"},
                {"regeocode":{"addressComponent":{"city":"青岛市"}}}]
            tools.weather.search_locations=AsyncMock(return_value={"items":[{"location_id":7}]})
            tools.weather.get_shooting_conditions=AsyncMock(return_value={"weather":"晴"})
            with patch("app.services.photo_agent.places.request",AsyncMock(side_effect=response)):
                result=await tools.conditions()
            tools.weather.search_locations.assert_awaited_once_with("青岛市","CN")
            tools.weather.get_shooting_conditions.assert_awaited_once_with(7,"")
            self.assertEqual(result["weather"],"晴")
        asyncio.run(run())


    def test_manual_city_search_does_not_require_or_send_phone_location(self):
        tools=PlaceTools(None)
        async def run():
            with patch("app.services.photo_agent.places.request",AsyncMock(return_value={
                "pois":[{"id":"B02","name":"海滨公园","location":"120.4,36.1"}]})) as api:
                result=await tools.nearby("海边",city="青岛")
                self.assertEqual(len(result["items"]),1)
                self.assertEqual(api.await_args.args[0],"/v3/place/text")
                self.assertNotIn("location",api.await_args.args[1])
        asyncio.run(run())
