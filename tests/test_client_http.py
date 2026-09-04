from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from router_imagegen.client import RouterImageClient
from tests.config_helpers import write_codex_config
from tests.http_stub import PNG_BYTES, ImageApiHandler, image_api_stub


class ClientHttpTests(unittest.TestCase):
    def test_generation_and_edit_use_real_http_shapes(self) -> None:
        with (
            image_api_stub() as base_url,
            tempfile.TemporaryDirectory() as temporary,
            tempfile.TemporaryDirectory() as codex_home,
        ):
            config = write_codex_config(codex_home, base_url=base_url)
            client = RouterImageClient(codex_config=config, max_attempts=1)
            generated = client.generate(prompt="a cat", size="1024x1024")
            image = Path(temporary) / "input.png"
            image.write_bytes(PNG_BYTES)
            edited = client.edit(
                prompt="change only the background",
                images=[image],
                size="1024x1024",
            )

        self.assertEqual(generated.images[0].data, PNG_BYTES)
        self.assertEqual(edited.request_id, "req_stub")
        self.assertEqual(
            ImageApiHandler.received_paths,
            ["/v1/images/generations", "/v1/images/edits"],
        )
        self.assertNotIn(b'"moderation"', ImageApiHandler.received_bodies[0])
        self.assertNotIn(b'name="moderation"', ImageApiHandler.received_bodies[1])
        self.assertIn(
            b'Content-Disposition: form-data; name="image[]"',
            ImageApiHandler.received_bodies[1],
        )


if __name__ == "__main__":
    unittest.main()
