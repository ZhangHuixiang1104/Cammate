"""Explicit offline demonstration. Deterministic tool requests, NOT an LLM."""

import io
import json
from PIL import Image
from .tools import PhotoTools


class DemoModel:
    def __init__(self):
        self.round = 0

    async def complete(self, messages, tools):
        self.round += 1

        def call(name, args, n):
            return {
                "id": f"demo-{self.round}-{n}",
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": json.dumps(args, ensure_ascii=False),
                },
            }

        if self.round == 1:
            return {
                "tool_calls": [
                    call("analyze_photo", {}, 1),
                    call("search_references", {"scene_type": "portrait"}, 2),
                    call(
                        "search_photography_knowledge",
                        {"query": "人物参考图融合与光线构图"},
                        3,
                    ),
                ]
            }
        if self.round == 2:
            observations = [
                json.loads(m["content"]) for m in messages if m.get("role") == "tool"
            ]
            references = next(
                (
                    x["items"]
                    for x in reversed(observations)
                    if x.get("items") and "post_id" in x["items"][0]
                ),
                [],
            )
            if references:
                return {
                    "tool_calls": [
                        call(
                            "propose_creation_plan",
                            {
                                "title": "离线演示：人物参考图融合",
                                "reference_post_id": references[0]["post_id"],
                                "rationale": "演示确认后接入原任务系统；尚未调用真实模型。",
                                "steps": [
                                    "检查人物与参考图的光线和比例",
                                    "确认后生成明确标记的本地预览",
                                ],
                            },
                            1,
                        )
                    ]
                }
            return {"content": "离线演示未找到可用参考作品，请先发布或启用演示作品。"}
        return {
            "content": "离线演示方案已准备。确认后创建原有融合任务；本次没有调用大模型。"
        }


class DemoTools(PhotoTools):
    async def _analyze(self):
        with Image.open(io.BytesIO(self.raw_bytes)) as picture:
            width, height = picture.size
        return {
            "scene": "portrait",
            "confidence": 0,
            "width": width,
            "height": height,
            "events": [
                {"type": "ui", "text": "离线演示仅读取图片尺寸，不代表视觉模型识别结果"}
            ],
            "mode": "offline_demo",
        }
