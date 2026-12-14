"""Bounded live Agent checks. Public city queries only; never creates image jobs."""
import asyncio
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import load_runtime_env
load_runtime_env()
from app.models.photo_agent import AgentInput
from app.services.photo_agent.client import ToolCallClient
from app.services.photo_agent.config import AgentSettings
from app.services.photo_agent.engine import execute
from app.services.photo_agent.tools import PhotoTools


async def main():
    cases = [
        ("city_places", "我没提供定位。请使用地点搜索工具，查中国山东青岛市的公园，选两个真实结果给我，不要编造摄影机位或开放时间。", "search_nearby_photo_spots"),
        ("photography_rag", "查一下摄影指南，手机近距离拍人像鼻子显大，具体该怎么改？", "search_photography_knowledge"),
    ]
    rows=[]
    for name, goal, required in cases:
        tools=PhotoTools(0, AgentInput(goal=goal), b"")
        try:
            result=await asyncio.wait_for(execute(ToolCallClient(), tools, goal, "", [],
                AgentSettings(), lambda *args: asyncio.sleep(0)), 90)
            matching=[s for s in result.steps if s["tool"]==required]
            assert matching and any(s["ok"] and not s["result"].get("error") for s in matching), name
            assert result.plan is None and all(s["tool"]!="propose_creation_plan" for s in result.steps)
            assert result.reply and len(result.reply["actions"])<=3 and len(result.message)<=310
            assert "**" not in result.message
            if name=="city_places":
                assert any(s["result"].get("items") for s in matching)
                assert any(e["kind"]=="place" for e in result.reply["evidence"])
            else:
                assert any(e["kind"]=="knowledge" for e in result.reply["evidence"])
            rows.append({"case":name,"passed":True,"tools":[s["tool"] for s in result.steps],
                "message":result.message,"evidence_kinds":[e["kind"] for e in result.reply["evidence"]]})
            print(json.dumps(rows[-1],ensure_ascii=False),flush=True)
        finally:
            await tools.aclose()
    print(json.dumps({"ok":True,"cases":rows,"paid_image_generation_calls":0},ensure_ascii=False))


if __name__=="__main__":asyncio.run(main())
