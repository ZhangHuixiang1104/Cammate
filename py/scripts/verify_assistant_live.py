"""Bounded real planning-model/MCP checks. Never confirms or creates image jobs."""

import asyncio
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import load_runtime_env
load_runtime_env()
from app.models.photo_agent import AgentInput
from app.services.photo_agent.client import ToolCallClient
from app.services.photo_agent.tools import PhotoTools
from app.services.photo_agent.engine import execute
from app.services.photo_agent.config import AgentSettings


async def main():
    rows, previous = [], []
    goals = [
        "周六去中国山东青岛海边拍人像，帮我查天气和日落时间，给一个简短拍摄安排。",
        "不想坐着，只调整成站姿，怎样拍自然一点？别重复整套安排。",
        "查一下摄影指南，手机近距离拍人像鼻子显大，具体该怎么改？",
    ]
    for i, goal in enumerate(goals):
        tools = PhotoTools(0, AgentInput(goal=goal), b"")
        try:
            result = await execute(ToolCallClient(), tools, goal, "", previous if i == 1 else [],
                                   AgentSettings(), lambda *args: asyncio.sleep(0))
            names = [step["tool"] for step in result.steps]
            print(json.dumps({"diagnostic_case": i, "message": result.message, "steps": result.steps}, ensure_ascii=False), flush=True)
            assert len(result.message) <= 310 and "**" not in result.message
            assert "propose_creation_plan" not in names and result.plan is None
            assert result.reply and len(result.reply["actions"]) <= 3
            if i == 0:
                assert {"search_locations", "get_shooting_conditions"} <= set(names)
                weather = next(item for item in result.reply["evidence"] if item["kind"] == "weather")
                today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
                assert weather["day"] == (today + timedelta(days=(5 - today.weekday()) % 7)).isoformat()
            if i == 2:
                assert "search_photography_knowledge" in names
                assert any(item["kind"] == "knowledge" for item in result.reply["evidence"])
            rows.append({"goal": goal, "message": result.message, "reply": result.reply, "tools": names,
                         "visible_chars": len(result.message), "pass": True})
            if i == 0:
                previous = result.history
        finally:
            await tools.aclose()
    print(json.dumps({"ok": True, "cases": rows, "paid_image_generation_calls": 0}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
