from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from PIL import Image

from providers.external_provider import ExternalProvider
from providers.vision.prompts import _build_prompt
from providers.vision.response_parser import _events_from_raw_text, _extract_text
from providers.vision.tip_policy import _history_tips, _is_duplicate_tip_against_recent


class VisionProviderTests(unittest.TestCase):
    def test_prompt_includes_mode_and_recent_context(self):
        prompt = _build_prompt("portrait", {"capture_mode": "portrait", "previous_tip_text": "请稳住相机"})
        self.assertIn("人像模式", prompt)
        self.assertIn("请稳住相机", prompt)
        self.assertIn("detector_scene=portrait", prompt)

    def test_structured_output_becomes_ordered_events(self):
        text = json.dumps({"strategy": {"grid": "center", "target_point_norm": [0.5, 0.5]},
                           "ui": {"text": "请增加画面留白", "level": "warn"},
                           "param": {"exposure_compensation": 1}})
        events = _events_from_raw_text(text, "portrait", {})
        self.assertEqual([e["type"] for e in events], ["strategy", "ui", "param", "done"])
        self.assertEqual(events[1]["level"], "warn")
        self.assertEqual(events[2]["exposure_compensation"], 1)

    def test_plain_text_and_internal_reasoning_keep_distinct_meanings(self):
        events = _events_from_raw_text("建议保持水平，增加画面留白", "general", {})
        self.assertEqual(events[-1], {"type": "done"})
        self.assertIn("保持水平", events[1]["text"])
        self.assertIsNone(_events_from_raw_text("", "general", {}))
        self.assertIsNone(_events_from_raw_text("我现在需要思考如何生成符合要求的JSON", "general", {}))

    def test_history_and_duplicate_policy(self):
        history = _history_tips({"recent_tip_texts": ["A", "B", "A"], "previous_tip_text": "B"})
        self.assertEqual(history, ["A", "B"])
        self.assertTrue(_is_duplicate_tip_against_recent("请稳住相机", ["请稳住相机"]))

    def test_openai_response_envelope(self):
        text = "建议保持水平"
        self.assertEqual(_extract_text({"choices": [{"message": {"content": text}}]}), text)

    def test_provider_uses_extracted_policies_without_real_cloud_request(self):
        image = io.BytesIO()
        Image.new("RGB", (8, 8), "red").save(image, "JPEG")
        encoded = base64.b64encode(image.getvalue()).decode("ascii")
        upstream = httpx.Response(200, request=httpx.Request("POST", "https://example.invalid/vision"),
            json={"choices": [{"message": {"content": "建议保持水平，增加画面留白"}}]})
        client = AsyncMock()
        client.post.return_value = upstream
        with patch("providers.external_provider.load_runtime_env"), patch.dict(os.environ, {"ARK_API_KEY": "test-only", "ARK_STRICT_CLOUD": "true"}):
            provider = ExternalProvider()
        with patch.object(provider, "_get_http_client", return_value=client):
            events = asyncio.run(provider.analyze(encoded, "general", {"capture_mode": "general"}))
        self.assertEqual(events[-1], {"type": "done"})
        client.post.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
