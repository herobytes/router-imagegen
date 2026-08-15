from __future__ import annotations

import unittest
from pathlib import Path

try:
    from finerouter_imagegen.mcp_server import _tool_result
except ImportError:
    _tool_result = None

from finerouter_imagegen.client import ImageData, ImageResponse


@unittest.skipIf(_tool_result is None, "mcp dependency is not installed")
class McpResultTests(unittest.TestCase):
    def test_returns_image_content_and_metadata(self) -> None:
        response = ImageResponse(
            images=[ImageData(data=b"png", mime_type="image/png", extension="png")],
            model="gpt-image-2",
            request_id="req_test",
        )
        result = _tool_result("generate", response, [Path("/tmp/cat.png")])
        self.assertEqual(result.content[0].type, "image")
        self.assertEqual(result.content[0].mimeType, "image/png")
        self.assertEqual(result.content[1].type, "text")
        self.assertIn("req_test", result.content[1].text)


if __name__ == "__main__":
    unittest.main()
