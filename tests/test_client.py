from __future__ import annotations

import base64
import os
import tempfile
import unittest
import urllib.error
from email.message import Message
from pathlib import Path
from unittest import mock

from finerouter_imagegen.client import (
    FineRouterClient,
    ImageGenerationError,
    encode_multipart,
    normalize_base_url,
)


PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class ClientTests(unittest.TestCase):
    def test_normalizes_base_url(self) -> None:
        self.assertEqual(
            normalize_base_url("https://api.finerouter.com"),
            "https://api.finerouter.com/v1",
        )
        self.assertEqual(
            normalize_base_url("https://api.finerouter.com/v1/"),
            "https://api.finerouter.com/v1",
        )
        self.assertEqual(
            normalize_base_url("http://127.0.0.1:8080"),
            "http://127.0.0.1:8080/v1",
        )
        with self.assertRaisesRegex(ValueError, "must use HTTPS"):
            normalize_base_url("http://example.com/v1")
        with self.assertRaisesRegex(ValueError, "embedded credentials"):
            normalize_base_url("https://key@example.com/v1")

    def test_generate_payload_contains_supported_fields(self) -> None:
        client = FineRouterClient(api_key="test")
        payload = client.build_generate_payload(
            prompt="a cat",
            n=2,
            size="1024x1024",
            quality="high",
            output_format="jpg",
            output_compression=80,
            moderation="low",
        )
        self.assertEqual(payload["output_format"], "jpeg")
        self.assertEqual(payload["n"], 2)
        self.assertNotIn("background", payload)

    def test_decodes_base64_generation_response(self) -> None:
        client = FineRouterClient(api_key="test")
        headers = Message()
        headers["x-request-id"] = "req_test"
        payload = {
            "created": 123,
            "data": [{"b64_json": base64.b64encode(PNG_BYTES).decode("ascii")}],
            "usage": {"total_tokens": 7},
        }
        with mock.patch.object(client, "_post", return_value=(payload, headers)):
            response = client.generate(prompt="a cat", size="1024x1024")
        self.assertEqual(response.images[0].data, PNG_BYTES)
        self.assertEqual(response.images[0].mime_type, "image/png")
        self.assertEqual(response.request_id, "req_test")
        self.assertEqual(response.usage["total_tokens"], 7)

    def test_multipart_contains_repeated_images_and_mask(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            first = Path(temporary) / "first.png"
            second = Path(temporary) / "second.png"
            mask = Path(temporary) / "mask.png"
            first.write_bytes(PNG_BYTES)
            second.write_bytes(PNG_BYTES)
            mask.write_bytes(PNG_BYTES)
            body, content_type = encode_multipart(
                [("prompt", "edit")],
                [("image[]", first), ("image[]", second), ("mask", mask)],
            )
            encoded = b"".join(body)
        self.assertTrue(content_type.startswith("multipart/form-data; boundary="))
        self.assertEqual(encoded.count(b'name="image[]"'), 2)
        self.assertIn(b'name="mask"', encoded)
        self.assertIn(b"edit", encoded)
        self.assertEqual(body.content_length, len(encoded))

    def test_missing_key_fails_before_network(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "OPENAI_API_KEY": "must-not-be-used",
                "OPENAI_BASE_URL": "https://example.invalid/v1",
            },
            clear=True,
        ):
            client = FineRouterClient(base_url="https://api.finerouter.com/v1")
            self.assertIsNone(client.api_key)
            self.assertIsNone(client.api_key_source)
            with self.assertRaisesRegex(ImageGenerationError, "FINEROUTER_API_KEY"):
                client.generate(prompt="a cat", size="1024x1024")

    def test_limits_retry_attempts_to_mcp_timeout_budget(self) -> None:
        with self.assertRaisesRegex(ValueError, "between 1 and 3"):
            FineRouterClient(api_key="test", max_attempts=4)

    def test_refuses_redirects_before_forwarding_credentials(self) -> None:
        client = FineRouterClient(api_key="test")
        redirect = urllib.error.HTTPError(
            client.endpoint("generations"),
            307,
            "Temporary Redirect",
            Message(),
            None,
        )
        with mock.patch.object(client._opener, "open", side_effect=redirect):
            with self.assertRaisesRegex(ImageGenerationError, "refusing to forward"):
                client.generate(prompt="a cat", size="1024x1024")

    def test_rejects_url_only_and_non_image_results(self) -> None:
        client = FineRouterClient(api_key="test")
        headers = Message()
        with self.assertRaisesRegex(ImageGenerationError, "URL downloads are disabled"):
            client._parse_image_response(
                {"data": [{"url": "http://127.0.0.1/private"}]},
                headers,
                model="gpt-image-2",
            )
        with self.assertRaisesRegex(ImageGenerationError, "not a valid"):
            client._parse_image_response(
                {
                    "data": [
                        {"b64_json": base64.b64encode(b"NOT AN IMAGE").decode("ascii")}
                    ]
                },
                headers,
                model="gpt-image-2",
            )


if __name__ == "__main__":
    unittest.main()
