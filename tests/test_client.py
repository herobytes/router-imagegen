from __future__ import annotations

import base64
import inspect
import io
import os
import tempfile
import traceback
import unittest
import urllib.error
from email.message import Message
from pathlib import Path
from unittest import mock

from router_imagegen.client import (
    RouterImageClient,
    ImageGenerationError,
    encode_multipart,
    normalize_base_url,
    USER_AGENT,
)
from router_imagegen import __version__
from router_imagegen.codex_config import CodexProviderConfigError
from tests.config_helpers import write_codex_config


PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class ClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.codex_home = tempfile.TemporaryDirectory()
        self.model_environment = mock.patch.dict(
            os.environ, {"ROUTER_IMAGE_MODEL": "auto"}
        )
        self.model_environment.start()

    def tearDown(self) -> None:
        self.model_environment.stop()
        self.codex_home.cleanup()

    def client(self, *, token: str = "test", **kwargs: object) -> RouterImageClient:
        config = write_codex_config(self.codex_home.name, token=token)
        return RouterImageClient(codex_config=config, **kwargs)  # type: ignore[arg-type]

    def test_normalizes_base_url(self) -> None:
        self.assertEqual(
            normalize_base_url("https://images.example/custom-api"),
            "https://images.example/custom-api",
        )
        self.assertEqual(
            normalize_base_url("https://images.example/openai/v1/"),
            "https://images.example/openai/v1",
        )
        self.assertEqual(
            normalize_base_url("http://127.0.0.1:8080/test-api"),
            "http://127.0.0.1:8080/test-api",
        )
        with self.assertRaisesRegex(ValueError, "must use HTTPS"):
            normalize_base_url("http://example.com/v1")
        with self.assertRaisesRegex(ValueError, "embedded credentials"):
            normalize_base_url("https://key@example.com/v1")

    def test_generate_payload_contains_supported_fields(self) -> None:
        client = self.client()
        payload = client.build_generate_payload(
            prompt="  第一行\n第二行  保留空格  ",
            n=2,
            size="1024x1024",
            quality="high",
            output_format="jpg",
            output_compression=80,
        )
        self.assertEqual(payload["output_format"], "jpeg")
        self.assertEqual(payload["n"], 2)
        self.assertEqual(payload["model"], "gpt-image-2.5-flare")
        self.assertEqual(payload["prompt"], "第一行\n第二行  保留空格")
        self.assertNotIn("background", payload)
        self.assertNotIn("moderation", payload)
        self.assertNotIn("model_profile", payload)

    def test_edit_defaults_to_sunburst_and_never_sends_auto(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / "input.png"
            image.write_bytes(PNG_BYTES)
            body, _content_type, preview = self.client().build_edit_request(
                prompt="  只改背景  ",
                images=[image],
                model="auto",
                size="1024x1024",
            )
            encoded = b"".join(body)
        self.assertEqual(preview["model"], "gpt-image-2.5-sunburst")
        self.assertEqual(preview["quality"], "high")
        self.assertEqual(preview["prompt"], "只改背景")
        self.assertNotIn(b'name="model"\r\n\r\nauto', encoded)
        self.assertNotIn(b'name="model_profile"', encoded)

    def test_request_model_overrides_configured_model_and_explicit_auto(self) -> None:
        client = self.client()
        with mock.patch.dict(os.environ, {"ROUTER_IMAGE_MODEL": "gpt-image-2"}):
            configured = client.build_generate_payload(prompt="configured")
            configured_precision = client.build_generate_payload(
                prompt="configured precision", model_profile="precision"
            )
            explicit = client.build_generate_payload(
                prompt="explicit",
                model="gpt-image-2.5-sunburst",
                model_profile="speed",
            )
            automatic = client.build_generate_payload(
                prompt="automatic", model="auto", model_profile="speed"
            )
            precision = client.build_generate_payload(
                prompt="precision", model="auto", model_profile="precision"
            )
        self.assertEqual(configured["model"], "gpt-image-2")
        self.assertEqual(configured_precision["model"], "gpt-image-2")
        self.assertEqual(explicit["model"], "gpt-image-2.5-sunburst")
        self.assertEqual(automatic["model"], "gpt-image-2.5-flare")
        self.assertEqual(precision["model"], "gpt-image-2.5-sunburst")

    def test_user_agent_matches_package_version(self) -> None:
        self.assertEqual(USER_AGENT, f"router-imagegen/{__version__}")

    def test_request_builders_do_not_expose_moderation(self) -> None:
        client = self.client()
        for builder in (client.build_generate_payload, client.build_edit_request):
            with self.subTest(builder=builder.__name__):
                self.assertNotIn("moderation", inspect.signature(builder).parameters)

    def test_decodes_base64_generation_response(self) -> None:
        client = self.client()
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

    def test_missing_config_fails_before_network_without_openai_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            missing = Path(temporary) / "missing.toml"
            with mock.patch.dict(
                os.environ,
                {"OPENAI_API_KEY": "must-not-be-used"},
                clear=True,
            ):
                with self.assertRaisesRegex(
                    CodexProviderConfigError, "config file was not found"
                ) as raised:
                    RouterImageClient(codex_config=missing)
        self.assertNotIn("must-not-be-used", str(raised.exception))

    def test_limits_retry_attempts_to_mcp_timeout_budget(self) -> None:
        with self.assertRaisesRegex(ValueError, "between 1 and 3"):
            self.client(max_attempts=4)

    def test_refuses_redirects_before_forwarding_credentials(self) -> None:
        client = self.client()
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
        client = self.client()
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

    def test_redacts_bearer_token_from_provider_error(self) -> None:
        client = self.client(token="super-secret-token")
        with self.assertRaises(ImageGenerationError) as raised:
            client._parse_image_response(
                {"error": {"message": "bad credential super-secret-token"}},
                Message(),
                model="gpt-image-2",
            )
        self.assertIn("[REDACTED]", str(raised.exception))
        self.assertNotIn("super-secret-token", str(raised.exception))
        self.assertIsNone(raised.exception.__cause__)
        rendered = "".join(traceback.format_exception(raised.exception))
        self.assertNotIn("super-secret-token", rendered)

    def test_redacts_bearer_token_from_http_error_body(self) -> None:
        client = self.client(token="super-secret-token")
        error = urllib.error.HTTPError(
            client.endpoint("generations"),
            401,
            "Unauthorized",
            Message(),
            io.BytesIO(
                b'{"error":{"message":"bad credential super-secret-token"}}'
            ),
        )
        with mock.patch.object(client._opener, "open", side_effect=error):
            with self.assertRaises(ImageGenerationError) as raised:
                client.generate(prompt="a cat", size="1024x1024")
        self.assertIn("[REDACTED]", str(raised.exception))
        self.assertNotIn("super-secret-token", str(raised.exception))

    def test_redacts_bearer_token_from_request_value_error(self) -> None:
        client = self.client(token="super-secret-token")
        with mock.patch.object(
            client._opener,
            "open",
            side_effect=ValueError(
                "Invalid header value b'Bearer super-secret-token'"
            ),
        ):
            with self.assertRaises(ImageGenerationError) as raised:
                client.generate(prompt="a cat", size="1024x1024")

        self.assertIn("[REDACTED]", str(raised.exception))
        self.assertNotIn("super-secret-token", str(raised.exception))
        self.assertIsNone(raised.exception.__cause__)
        rendered = "".join(traceback.format_exception(raised.exception))
        self.assertNotIn("super-secret-token", rendered)


if __name__ == "__main__":
    unittest.main()
