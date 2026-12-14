import asyncio
import base64
import io
import json
import unittest
from unittest.mock import patch

import httpx
from PIL import Image
from providers.image_edit_provider import DoubaoImageEditProvider
from providers.image_errors import ImageGenerationError


class CloudGenerationTests(unittest.TestCase):
    def setUp(self):
        data = io.BytesIO()
        Image.new("RGB", (128, 128), "green").save(data, "PNG")
        self.image = base64.b64encode(data.getvalue()).decode()

    def run_request(self, handler):
        original = httpx.AsyncClient
        with patch.dict(
            "os.environ",
            {
                "COMMUNITY_IMAGE_API_URL": "https://image.example.test/images/generations",
                "COMMUNITY_IMAGE_API_KEY": "test-key",
                "COMMUNITY_IMAGE_MODEL": "doubao-seedream-5-5-test",
                "COMMUNITY_IMAGE_RESPONSE_FORMAT": "b64_json",
            },
        ), patch(
            "providers.image_edit_provider.httpx.AsyncClient",
            side_effect=lambda **kwargs: original(
                transport=httpx.MockTransport(handler), **kwargs
            ),
        ):
            provider = DoubaoImageEditProvider(config_prefix="COMMUNITY_IMAGE")
            return asyncio.run(
                provider.retouch(
                    self.image,
                    "portrait_beauty",
                    0.5,
                    scene_hint="portrait",
                    custom_prompt="已确认：柔和侧光",
                    reference_images=[self.image, self.image],
                )
            )

    def test_seedream_multi_image_input_and_validated_cloud_result(self):
        captured = []

        def handler(request):
            captured.append(json.loads(request.content))
            return httpx.Response(200, json={"data": [{"b64_json": self.image}]})

        result = self.run_request(handler)
        self.assertEqual(result.provider, "seedream")
        self.assertEqual(len(captured), 1)
        self.assertEqual(len(captured[0]["image"]), 2)
        self.assertIn("柔和侧光", captured[0]["prompt"])
        self.assertNotIn("sequential_image_generation", captured[0])
        self.assertTrue(result.image_base64)

    def test_http_auth_failure_is_permanent_and_not_repeated(self):
        calls = []

        def handler(request):
            calls.append(1)
            return httpx.Response(401, json={"error": "denied"})

        with self.assertRaises(ImageGenerationError) as e:
            self.run_request(handler)
        self.assertFalse(e.exception.retryable)
        self.assertEqual(e.exception.code, "image_authentication")
        self.assertEqual(len(calls), 1)

    def test_http_200_with_invalid_image_is_not_success(self):
        def handler(request):
            return httpx.Response(
                200, json={"data": [{"b64_json": "not-a-real-image"}]}
            )

        with self.assertRaises(ImageGenerationError) as e:
            self.run_request(handler)
        self.assertEqual(e.exception.code, "image_invalid_response")

    def test_transient_failure_is_not_hidden_by_local_preview(self):
        with self.assertRaises(ImageGenerationError) as e:
            self.run_request(lambda req: httpx.Response(503, json={"error": "offline"}))
        self.assertFalse(e.exception.retryable)
        self.assertEqual(e.exception.code, "image_outcome_unknown")


if __name__ == "__main__":
    unittest.main()
