from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from finerouter_imagegen.client import FineRouterClient
from tests.http_stub import PNG_BYTES, ImageApiHandler, image_api_stub


class ClientHttpTests(unittest.TestCase):
    def test_generation_and_edit_use_real_http_shapes(self) -> None:
        with image_api_stub() as base_url, tempfile.TemporaryDirectory() as temporary:
            client = FineRouterClient(
                api_key="test-key",
                base_url=base_url,
                max_attempts=1,
            )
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
        self.assertIn(
            b'Content-Disposition: form-data; name="image[]"',
            ImageApiHandler.received_bodies[1],
        )


if __name__ == "__main__":
    unittest.main()
