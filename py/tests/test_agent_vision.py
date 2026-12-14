import asyncio
import base64
import io
import json
import unittest
import httpx
from unittest.mock import AsyncMock, patch
from PIL import Image
from app.services.photo_agent.client import AgentModelError, ToolCallClient
from app.services.photo_agent import vision


class AgentVisionTests(unittest.TestCase):
    def setUp(self):
        output = io.BytesIO()
        Image.new("RGB", (1600, 800), "green").save(output, "PNG")
        self.image = output.getvalue()
        self.result = {
            "scene": "illustration",
            "subject_description": "绿色矩形示意图",
            "composition": "主体居中",
            "lighting": "纯色图无法推断拍摄光线",
            "suggestions": ["真实照片可通过侧光改善层次"],
            "uncertainties": ["不能推断相机稳定性"],
        }

    def test_static_analysis_uses_vision_credentials_and_multimodal_input(self):
        with patch.dict(
            "os.environ",
            {
                "ARK_CHAT_API_URL": "https://vision.example.test/chat/completions",
                "ARK_API_KEY": "vision-test-key",
                "ARK_MODEL": "vision-model",
            },
        ), patch.object(vision, "ToolCallClient") as factory:
            client = factory.return_value
            client.complete = AsyncMock(
                return_value={"content": json.dumps(self.result, ensure_ascii=False)}
            )
            data = asyncio.run(vision.analyze_photo(self.image))
            self.assertEqual(data["source"], "configured_vision_model")
            factory.assert_called_once_with(
                endpoint=(
                    "https://vision.example.test/chat/completions",
                    "vision-test-key",
                    "vision-model",
                )
            )
            args = client.complete.await_args.args
            self.assertTrue(client.complete.await_args.kwargs["json_output"])
            self.assertEqual(args[1], [])
            blocks = args[0][0]["content"]
            self.assertIn("静态", blocks[0]["text"])
            with Image.open(
                io.BytesIO(
                    base64.b64decode(blocks[1]["image_url"]["url"].split(",")[1])
                )
            ) as image:
                self.assertEqual(image.format, "JPEG")
                self.assertEqual(image.size, (1024, 512))

    def test_invalid_vision_output_does_not_silently_fall_back(self):
        with patch.object(vision, "ToolCallClient") as factory:
            factory.return_value.complete = AsyncMock(
                return_value={"content": "not JSON"}
            )
            with self.assertRaises(AgentModelError) as exc:
                asyncio.run(vision.analyze_photo(self.image))
            self.assertEqual(exc.exception.code, "vision_invalid_response")

    def test_empty_vision_key_does_not_inherit_planning_key(self):
        with patch.dict("os.environ", {"PHOTO_AGENT_API_KEY": "planning-key"}):
            with self.assertRaises(AgentModelError):
                ToolCallClient(
                    endpoint=(
                        "https://vision.example.test/chat/completions",
                        "",
                        "vision-model",
                    )
                )

    def test_deepseek_json_mode_disables_thinking_and_omits_empty_tools(self):
        captured = []

        def handle(request):
            captured.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"role": "assistant", "content": '{"ok":true}'}}
                    ]
                },
            )

        original_client = httpx.AsyncClient
        client = ToolCallClient(
            endpoint=(
                "https://api.deepseek.com/chat/completions",
                "test-key",
                "test-model",
            )
        )
        with patch(
            "app.services.photo_agent.client.httpx.AsyncClient",
            side_effect=lambda **kwargs: original_client(
                transport=httpx.MockTransport(handle), **kwargs
            ),
        ):
            asyncio.run(
                client.complete(
                    [{"role": "user", "content": "return json"}], [], json_output=True
                )
            )
        self.assertEqual(captured[0]["thinking"], {"type": "disabled"})
        self.assertEqual(captured[0]["response_format"], {"type": "json_object"})
        self.assertNotIn("tools", captured[0])


if __name__ == "__main__":
    unittest.main()
