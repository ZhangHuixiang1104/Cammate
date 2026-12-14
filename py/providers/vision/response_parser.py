"""Cloud output parsing and event normalization."""

from __future__ import annotations

import json
import re
from typing import Any

from .tip_policy import _extract_ui_tip
from .guidance import decision_events


def _extract_text(response_data: dict[str, Any]) -> str:
    # 1) Some APIs provide output_text directly.
    output_text = response_data.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()
    if isinstance(output_text, list):
        text_parts = []
        for item in output_text:
            if isinstance(item, str):
                text_parts.append(item)
            elif isinstance(item, dict):
                txt = item.get("text") or item.get("output_text")
                if isinstance(txt, str):
                    text_parts.append(txt)
        if text_parts:
            return "\n".join(text_parts).strip()

    # 2) Ark/OpenAI-like response.output[].content[].text
    # Only consume assistant message text, never reasoning summary.
    outputs = response_data.get("output")
    if isinstance(outputs, list):
        text_parts = []
        for out in outputs:
            if not isinstance(out, dict):
                continue
            if str(out.get("type", "")).strip().lower() != "message":
                continue
            content = out.get("content")
            if not isinstance(content, list):
                continue
            for part in content:
                if not isinstance(part, dict):
                    continue
                if isinstance(part.get("json"), dict):
                    return json.dumps(part["json"], ensure_ascii=False)
                txt = part.get("text") or part.get("output_text")
                if isinstance(txt, str) and txt.strip():
                    text_parts.append(txt.strip())
        if text_parts:
            return "\n".join(text_parts).strip()

    # 3) Backward compatibility for chat-completions-like shape.
    content = response_data.get("choices", [{}])[0].get("message", {}).get("content")
    if isinstance(content, str) and content.strip():
        return content.strip()
    if isinstance(content, list):
        text_parts: list[str] = []
        for part in content:
            if isinstance(part, dict):
                txt = part.get("text")
                if isinstance(txt, str) and txt.strip():
                    text_parts.append(txt.strip())
            elif isinstance(part, str) and part.strip():
                text_parts.append(part.strip())
        if text_parts:
            return "\n".join(text_parts).strip()

    return ""


def _parse_strict_json_output(raw_text: str) -> dict[str, Any] | None:
    text = raw_text.strip()
    if text.startswith("```json\n") and text.endswith("```"):
        text = text[8:-3].strip()
    if not text:
        return None

    try:
        obj = json.loads(text)
        if not isinstance(obj, dict):
            return None
        if "state" in obj:
            return obj
        # Compatibility for previous model adapters.
        strategy = obj.get("strategy")
        ui = obj.get("ui")
        if not isinstance(strategy, dict) or not isinstance(ui, dict):
            return None
        return obj
    except Exception:
        return None


def _events_from_raw_text(
    raw_text: str,
    detected_scene: str,
    client_context: dict[str, Any],
) -> list[dict[str, Any]] | None:
    parsed = _parse_strict_json_output(raw_text)
    if client_context.get("guidance_contract_version") == 2:
        if not isinstance(parsed,dict) or not {"state","issue_level","certainty"} <= parsed.keys():
            return None
    if parsed is not None:
        if "state" in parsed:
            return decision_events(parsed)
        events = _normalize_events(parsed, detected_scene, client_context)
        tip = _extract_ui_tip(events)
        if _looks_like_internal_reasoning(tip):
            return None
        return events
    return _events_from_plain_text(raw_text, detected_scene, client_context)


def _normalize_events(
    data: dict[str, Any],
    detected_scene: str,
    client_context: dict[str, Any],
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    strategy = data.get("strategy", {})
    ui = data.get("ui", {})
    target = data.get("target")
    param = data.get("param")
    capture_mode = str(client_context.get("capture_mode") or "auto").strip().lower()
    raw_grid = str(strategy.get("grid", "")).strip().lower()
    grid = (
        raw_grid
        if raw_grid in {"thirds", "center", "none"}
        else "none"
    )
    target_point = strategy.get("target_point_norm")

    events.append(
        {
            "type": "strategy",
            "grid": grid,
            "target_point_norm": target_point,
        }
    )

    if isinstance(target, dict):
        events.append(
            {
                "type": "target",
                "bbox_norm": target.get("bbox_norm", [0.2, 0.2, 0.8, 0.8]),
                "center_norm": target.get("center_norm", [0.5, 0.5]),
            }
        )

    ui_text = str(ui.get("text", "")).strip()
    if not ui_text:
        ui_text = "云端未返回建议，请重试"
    events.append({"type": "ui", "text": ui_text, "level": ui.get("level", "info")})

    if isinstance(param, dict) and "exposure_compensation" in param:
        try:
            ev = int(round(float(param["exposure_compensation"])))
        except Exception:
            ev = 0
        events.append(
            {
                "type": "param",
                "exposure_compensation": ev,
            }
        )

    events.append({"type": "done"})
    return events


def _events_from_plain_text(
    raw_text: str,
    detected_scene: str,
    client_context: dict[str, Any],
) -> list[dict[str, Any]] | None:
    text = (raw_text or "").strip()
    if not text:
        return None
    if _looks_like_internal_reasoning(text):
        return None

    if text.startswith(("{", "[", "```")):
        return None

    lines = [x.strip() for x in text.splitlines() if x.strip()]
    if not lines:
        return None

    # remove markdown heading/bullet noise and keep first actionable sentence
    cleaned: list[str] = []
    for line in lines:
        line = re.sub(r"^[#>*\\-\\d\\.\\s]+", "", line).strip()
        if line:
            cleaned.append(line)
    if not cleaned:
        return None

    banned_tokens = (
        "json",
        "schema",
        "strategy",
        "target_point_norm",
        "grid",
        "exposure_compensation",
        "输出",
        "字段",
        "约束",
        "我现在需要",
        "生成符合要求",
        "思考",
    )
    filtered = [
        x for x in cleaned if not any(tok in x.lower() for tok in banned_tokens)
    ]
    if not filtered:
        return None
    cleaned = filtered

    tip = ""
    for line in cleaned:
        if any(
            k in line
            for k in (
                "建议",
                "对齐",
                "放在",
                "靠近",
                "留白",
                "构图",
                "水平",
                "稳住",
                "曝光",
                "主体",
            )
        ):
            tip = line
            break
    if not tip:
        tip = cleaned[0]
    if _looks_like_internal_reasoning(tip):
        return None
    tip = tip[:60]

    capture_mode = str(client_context.get("capture_mode") or "auto").strip().lower()

    return [
        {
            "type": "strategy",
            "grid": "none",
            "target_point_norm": None,
        },
        {
            "type": "ui",
            "text": tip,
            "level": "info",
        },
        {"type": "done"},
    ]


def _looks_like_internal_reasoning(text: str) -> bool:
    lowered = text.strip().lower()
    if not lowered:
        return True
    markers = (
        "我现在",
        "我现在需要",
        "首先",
        "接下来",
        "然后",
        "不对",
        "等下",
        "再调整",
        "schema",
        "json",
        "target_point_norm",
        "exposure_compensation",
        "输出",
        "字段",
        "思考",
    )
    return any(marker in lowered for marker in markers)


def _default_grid(detected_scene: str, capture_mode: str) -> str:
    if capture_mode == "portrait" or detected_scene == "portrait":
        return "center"
    if capture_mode == "food":
        return "thirds"
    if detected_scene in {"landscape", "food"}:
        return "thirds"
    if capture_mode == "general":
        return "thirds"
    if detected_scene == "night":
        return "none"
    return "none"


def _default_target_point(detected_scene: str, grid: str) -> list[float]:
    if grid == "center":
        return [0.5, 0.52]
    if detected_scene == "landscape":
        return [0.5, 0.35]
    if detected_scene == "food":
        return [0.5, 0.62]
    if detected_scene == "portrait":
        return [0.55, 0.45]
    if grid == "thirds":
        return [0.67, 0.5]
    return [0.5, 0.5]
