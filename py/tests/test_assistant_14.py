"""Public answer, text-only conversations and outdoor boundary regressions."""

import asyncio
from contextlib import closing
from datetime import datetime, timedelta
import json
import unittest
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

from app.core import database
from app.models.photo_agent import AgentInput, TurnInput
from app.services.photo_agent import conversations, service, store
from app.services.photo_agent.engine import execute
from app.services.photo_agent.config import AgentSettings
from app.services.photo_agent.outdoor import OutdoorTools, OutdoorUnavailable, _request
from app.services.photo_agent.replies import parse_reply, evidence, message, guard_weather
from app.services.photo_agent.tools import PhotoTools
import test_photo_agent as fixtures


class AssistantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.PhotoAgentTests.setUpClass.__func__(cls)

    def setUp(self):
        fixtures.PhotoAgentTests.setUp(self)

    def test_structured_answer_budget_and_markdown_cleanup(self):
        reply = parse_reply(json.dumps({"summary": "**先调整拍摄距离。**", "actions": ["后退再取景"], "details": "补充解释"}))
        self.assertEqual(reply.summary, "先调整拍摄距离。")
        self.assertNotIn("*", message(reply))
        for data in [{"summary": "长" * 101}, {"summary": "ok", "actions": ["a"] * 4},
                     {"summary": "ok", "actions": ["长" * 66]}]:
            with self.assertRaises(ValueError):
                parse_reply(json.dumps(data))

    def test_weather_failure_cannot_surface_model_guessed_sunset(self):
        draft = parse_reply('{"summary":"我估计日落16:50，15:30开始拍。"}')
        result = guard_weather(draft, [{"tool":"get_shooting_conditions","ok":False,"result":{"error":"timeout"}}])
        self.assertNotIn("16:50", message(result))
        self.assertNotIn("15:30", message(result))
        self.assertIn("没查到", result.summary)

    def test_format_repair_is_bounded_and_cannot_call_tools(self):
        model = Mock()
        model.complete = AsyncMock(side_effect=[{"content": "冗长" * 200},
            {"content": json.dumps({"summary": "先后退一点，再看脸部比例。", "actions": ["避免超广角贴脸"]})}])
        tools = PhotoTools(1, AgentInput(goal="如何拍人像"), b"")
        result = asyncio.run(execute(model, tools, "如何拍人像", "", [], AgentSettings(), AsyncMock()))
        self.assertEqual(model.complete.await_count, 2)
        self.assertEqual(model.complete.await_args_list[1].args[1], [])
        self.assertEqual(result.reply["summary"], "先后退一点，再看脸部比例。")

    def test_text_only_answer_is_durable_and_does_not_create_an_image_job(self):
        cid = conversations.create(1, "拍摄安排")["id"]
        run = conversations.submit(1, cid, TurnInput(goal="海边拍照如何安排", request_id="outdoor-turn-01"), AgentSettings())
        claim = conversations.claim(AgentSettings())
        model = Mock()
        model.complete = AsyncMock(return_value={"content": json.dumps({"summary": "可以先确认城市和日期。", "follow_up": "你准备哪天、去哪个城市拍？"})})
        result = asyncio.run(service.run_agent(1, AgentInput(goal="海边拍照如何安排"), model=model, claimed=claim))
        self.assertEqual(result.status, "completed")
        restored = conversations.read(1, cid)
        self.assertFalse(restored["has_photo"])
        self.assertEqual(restored["turns"][0]["reply"]["follow_up"], "你准备哪天、去哪个城市拍？")
        with closing(database.open_db()) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM community_creative_jobs").fetchone()[0], 0)
        self.assertIsNone(store.view_run(1, run.run_id).plan)

    def test_missing_photo_cannot_be_analyzed_or_used_for_generation(self):
        tools = PhotoTools(1, AgentInput(goal="看看这张图"), b"")
        with self.assertRaises(ValueError):
            asyncio.run(tools.call("analyze_photo", {}))
        with self.assertRaises(ValueError):
            asyncio.run(tools.call("propose_creation_plan", fixtures.PLAN))

    def test_evidence_only_comes_from_successful_calls(self):
        steps = [{"tool": "get_shooting_conditions", "ok": False, "result": {"location": "虚构"}},
                 {"tool": "search_photography_knowledge", "ok": True,
                  "result": {"items": [{"source_id": "photo-guide-7", "title": "透视与距离", "text": "先调整距离"}]}}]
        result = evidence(steps)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["kind"], "knowledge")
        self.assertEqual(result[0]["excerpt"], "先调整距离")


class OutdoorTests(unittest.TestCase):
    def setUp(self):
        self.tools = OutdoorTools()
        self.today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
        self.geo = {"results": [{"id": 1, "name": "青岛市", "admin1": "山东省", "country": "中国",
                                 "latitude": 36.067, "longitude": 120.383, "timezone": "Asia/Shanghai"}]}
        self.forecast = {"daily": {"time": [self.today], "sunrise": [self.today + "T06:50"],
                        "sunset": [self.today + "T16:45"], "weather_code": [2],
                        "precipitation_probability_max": [20], "wind_speed_10m_max": [15]}}

    def test_lookup_forecast_and_cache_preserve_source_date_and_timezone(self):
        request = AsyncMock(side_effect=[self.geo, self.forecast])
        async def run():
            await self.tools.search_locations("青岛", "CN")
            first = await self.tools.get_shooting_conditions(1, self.today)
            second = await self.tools.get_shooting_conditions(1, self.today)
            self.assertEqual(first, second)
            self.assertEqual(first["timezone"], "Asia/Shanghai")
            self.assertEqual(first["rain_probability"], 20)
            self.assertEqual(first["source"], "Open-Meteo")
            self.assertEqual(first["light_windows"][1]["start"], "15:45")
            self.assertEqual(request.await_count, 2)
            self.assertEqual(request.await_args_list[0].args[1]["name"], "青岛市")
        with patch("app.services.photo_agent.outdoor._request", request):
            asyncio.run(run())

    def test_unsearched_location_and_arbitrary_url_are_rejected(self):
        with self.assertRaises(ValueError):
            asyncio.run(self.tools.get_shooting_conditions(999, self.today))
        with self.assertRaises(ValueError):
            asyncio.run(_request("http://127.0.0.1/", {}))

    def test_network_failure_and_date_mismatch_never_fabricate_weather(self):
        async def run():
            await self.tools.search_locations("青岛")
            mismatch = {"daily": {"time": ["2000-01-01"]}}
            with patch("app.services.photo_agent.outdoor._request", AsyncMock(return_value=mismatch)):
                result = await self.tools.get_shooting_conditions(1, self.today)
                self.assertIn("error", result)
                self.assertNotIn("sunset", result)
            with patch("app.services.photo_agent.outdoor._request", AsyncMock(side_effect=OutdoorUnavailable())):
                result = await self.tools.get_shooting_conditions(1, self.today)
                self.assertIn("error", result)
            future = (datetime.now(ZoneInfo("Asia/Shanghai")).date() + timedelta(days=30)).isoformat()
            self.assertIn("error", await self.tools.get_shooting_conditions(1, future))
        with patch("app.services.photo_agent.outdoor._request", AsyncMock(return_value=self.geo)):
            asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
