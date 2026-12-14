"""Validate concise answers and attach evidence from actual successful tool calls."""

import json
import re
from pydantic import BaseModel, ConfigDict, Field, model_validator


def plain(value: str) -> str:
    value = re.sub(r"```[^\n]*\n?|```", "", value)
    value = re.sub(r"\[([^\]]+)\]\([^\n)]+\)", r"\1", value)
    value = re.sub(r"(?m)^\s*(?:#{1,6}\s+|[-*+]\s+|\d+[.)、]\s*)", "", value)
    return value.replace("**", "").replace("__", "").replace("`", "").strip()


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    summary: str = Field(min_length=1, max_length=100)
    actions: list[str] = Field(default_factory=list, max_length=3)
    follow_up: str = Field(default="", max_length=50)
    details: str = Field(default="", max_length=1200)

    @model_validator(mode="after")
    def budget(self):
        if any(not a.strip() or len(a) > 65 for a in self.actions):
            raise ValueError("invalid action length")
        if len(self.summary) + sum(map(len, self.actions)) + len(self.follow_up) > 300:
            raise ValueError("answer exceeds visible budget")
        return self


def parse_reply(content: str) -> Reply:
    clean = content.strip()
    if clean.startswith("```"):
        clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", clean)
    if clean.startswith("{"):
        data = json.loads(clean)
        if not isinstance(data, dict):
            raise ValueError("answer must be an object")
        for key in ("summary", "follow_up", "details"):
            if isinstance(data.get(key), str):
                data[key] = plain(data[key])
        if isinstance(data.get("actions"), list):
            data["actions"] = [plain(x) if isinstance(x, str) else x for x in data["actions"]]
        return Reply.model_validate(data)
    # Compatibility for previous model adapters and short historical answers.
    clean = plain(clean)
    if not clean or len(clean) > 100:
        raise ValueError("answer needs structured formatting")
    return Reply(summary=clean)


def message(reply: Reply) -> str:
    return "\n".join(x for x in [reply.summary, *reply.actions, reply.follow_up] if x)


def evidence(steps: list) -> list[dict]:
    items, seen = [], set()
    for step in steps:
        result = step.get("result") or {}
        if not step.get("ok") or "error" in result:
            continue
        tool = step.get("tool")
        if tool == "search_photography_knowledge":
            for hit in result.get("items", [])[:3]:
                key = ("knowledge", hit.get("source_id"))
                if key not in seen:
                    items.append({"kind": "knowledge", "title": str(hit.get("title", "摄影指南"))[:100],
                                  "source_id": str(hit.get("source_id", ""))[:80], "excerpt": str(hit.get("text", ""))[:160]})
                    seen.add(key)
        elif tool == "search_references":
            for hit in result.get("items", [])[:3]:
                key = ("reference", hit.get("post_id"))
                if key not in seen and isinstance(hit.get("post_id"), int):
                    items.append({"kind": "reference", "post_id": hit["post_id"],
                                  "title": str(hit.get("caption") or hit.get("place_tag") or "参考作品")[:100],
                                  "reason": str(hit.get("reason", ""))[:120]})
                    seen.add(key)
        elif tool in {"get_shooting_conditions", "get_current_shooting_conditions"}:
            items.append({"kind": "weather", **{k: result.get(k) for k in
                ("location", "day", "timezone", "sunrise", "sunset", "weather", "rain_probability", "wind_kmh", "fetched_at")},
                "source": "Open-Meteo", "url": "https://open-meteo.com/"})
        elif tool == "search_nearby_photo_spots":
            for value in result.get("items", [])[:3]:
                items.append({"kind":"place","name":value.get("name",""),"address":value.get("address",""),
                              "distance_m":value.get("distance_m",""),"navigation_url":value.get("navigation_url",""),"source":"高德地图"})
        elif tool == "get_walking_route":
            items.append({"kind":"route","destination":result.get("destination",""),
                          "distance_m":result.get("distance_m"),"duration_seconds":result.get("duration_seconds"),
                          "navigation_url":result.get("navigation_url",""),"source":"高德地图"})
    return items[:8]


def guard_weather(reply: Reply, steps: list) -> Reply:
    attempted = any(step.get("tool") in {"get_shooting_conditions", "get_current_shooting_conditions"} for step in steps)
    verified = any(step.get("tool") in {"get_shooting_conditions", "get_current_shooting_conditions"} and step.get("ok")
                   and "error" not in (step.get("result") or {}) for step in steps)
    if attempted and not verified:
        return Reply(summary="这次没查到可靠的天气和日出日落，具体拍摄时段先不定。",
                     actions=["可以先选开阔、背景简洁的位置，避免地平线穿过头部。",
                              "天气恢复查询后，再结合日落与风雨情况确定时段。"])
    return reply
