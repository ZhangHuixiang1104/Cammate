"""Framework-independent bounded tool loop. Only the application executes tools."""

import asyncio
from dataclasses import dataclass
import json
import time

from .config import AgentSettings
from .tools import TOOL_DEFINITIONS

from .prompts import SYSTEM_PROMPT, REPAIR_PROMPT
from .replies import parse_reply, message as reply_message, evidence, guard_weather
from datetime import datetime
from zoneinfo import ZoneInfo


class AgentLimitError(RuntimeError):
    pass


@dataclass
class Outcome:
    message: str
    steps: list
    history: list
    plan: object
    reply: dict | None = None


async def execute(
    client,
    registry,
    goal: str,
    place_tag: str,
    previous: list,
    settings: AgentSettings,
    emit,
) -> Outcome:
    turn = [
        {
            "role": "user",
            "content": json.dumps(
                {
                    "goal": goal,
                    "selected_reference_id": getattr(
                        getattr(registry, "request", None), "reference_id", None
                    ),
                    "place_tag": place_tag,
                    "current_location_available": bool(
                        getattr(getattr(registry, "request", None), "location", None)
                    ),
                    "photo_attached": bool(getattr(registry, "raw_bytes", b"")),
                    "current_time": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(
                        timespec="minutes"
                    ),
                    "user_timezone": "Asia/Shanghai",
                },
                ensure_ascii=False,
            ),
        }
    ]
    history = [{"role": "system", "content": SYSTEM_PROMPT}, *previous, *turn]
    steps, used_ids, calls = [], set(), 0
    message = ""
    repairing = False
    for number in range(settings.max_rounds):
        await emit("model_started", {"round": number + 1})
        # Give providers a snapshot, not a list that later gets mutated in place.
        answer = await client.complete(list(history), [] if repairing else TOOL_DEFINITIONS)
        if not isinstance(answer, dict):
            raise ValueError("invalid assistant response")
        call_list = answer.get("tool_calls") or []
        if not isinstance(call_list, list) or len(call_list) > settings.max_tools - calls:
            raise AgentLimitError("tool call limit exceeded")
        if repairing and call_list:
            raise ValueError("tools are disabled during answer repair")
        if not call_list:
            content = answer.get("content")
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty assistant result")
            try:
                reply = parse_reply(content)
            except ValueError:
                if repairing or number == settings.max_rounds - 1:
                    raise ValueError("assistant answer violates display contract")
                history.extend(
                    [
                        {"role": "assistant", "content": content[:6000]},
                        {"role": "system", "content": REPAIR_PROMPT},
                    ]
                )
                repairing = True
                continue
            reply = guard_weather(reply, steps)
            message = reply_message(reply)
            final = {"role": "assistant", "content": reply.model_dump_json()}
            turn.append(final)
            public = {**reply.model_dump(), "evidence": evidence(steps)}
            return Outcome(message, steps, turn, registry.plan, public)
        # Retain provider-required reasoning only in private protocol history.
        assistant = {
            key: answer[key]
            for key in ("content", "tool_calls", "reasoning_content")
            if key in answer
        }
        assistant["role"] = "assistant"
        history.append(assistant)
        turn.append(assistant)
        for call in call_list:
            if not isinstance(call, dict) or call.get("type") != "function":
                raise ValueError("invalid tool call envelope")
            call_id, function = call.get("id"), call.get("function")
            if (
                not isinstance(call_id, str)
                or not call_id
                or len(call_id) > 200
                or call_id in used_ids
                or not isinstance(function, dict)
            ):
                raise ValueError("invalid or repeated tool call id")
            used_ids.add(call_id)
            name = function.get("name")
            if not isinstance(name, str) or len(name) > 64:
                raise ValueError("invalid tool name")
            calls += 1
            await emit("tool_started", {"tool": name, "call_id": call_id})
            started = time.monotonic()
            arguments = {}
            try:
                raw = function.get("arguments")
                if not isinstance(raw, str) or len(raw) > 8000:
                    raise ValueError("invalid tool arguments")
                arguments = json.loads(raw)
                if not isinstance(arguments, dict):
                    raise ValueError("tool arguments must be an object")
                async with asyncio.timeout(settings.tool_timeout):
                    result = await registry.call(name, arguments)
            except ValueError:
                arguments = {}
                hint = "工具名称或参数无效，或不满足方案前置条件；请修正。"
                if name == "analyze_photo" and not getattr(registry, "raw_bytes", b""):
                    hint = "当前没有上传照片。可以邀请用户上传，或直接讨论拍法、查询拍摄安排。"
                elif name == "get_shooting_conditions":
                    hint = "地点编号必须来自当前轮次search_locations实际返回的候选，日期须为YYYY-MM-DD；先核对，不猜编号。"
                result = {"error": hint}
            if not isinstance(result, dict):
                raise ValueError("invalid tool observation")
            encoded = json.dumps(result, ensure_ascii=False)
            if len(encoded) > 16000:
                raise AgentLimitError("tool observation too large")
            step = {
                "tool": name,
                "ok": "error" not in result,
                "arguments": arguments,
                "result": result,
                "elapsed_ms": int((time.monotonic() - started) * 1000),
            }
            steps.append(step)
            await emit("tool_finished", step)
            observation = {"role": "tool", "tool_call_id": call_id, "content": encoded}
            history.append(observation)
            turn.append(observation)
        if registry.plan is not None:
            # A validated plan is the human review boundary; don't spend an
            # additional round if the tool budget has already been exhausted.
            if number == settings.max_rounds - 1:
                message = "方案已准备，确认后才创建融合任务。"
                turn.append({"role": "assistant", "content": message})
                reply = parse_reply(message)
                return Outcome(
                    message,
                    steps,
                    turn,
                    registry.plan,
                    {**reply.model_dump(), "evidence": evidence(steps)},
                )
    raise AgentLimitError("agent reached the step limit without a result")
