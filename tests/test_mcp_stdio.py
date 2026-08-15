from __future__ import annotations

import asyncio
import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tests.http_stub import PNG_BYTES, ImageApiHandler, image_api_stub


class McpStdioTests(unittest.TestCase):
    def test_stdio_handshake_lists_and_calls_tools(self) -> None:
        async def exercise() -> None:
            parameters = StdioServerParameters(
                command=sys.executable,
                args=["-m", "finerouter_imagegen.mcp_server"],
            )
            async with stdio_client(parameters) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    names = {tool.name for tool in listed.tools}
                    self.assertEqual(
                        names,
                        {"generate_image", "edit_image", "get_image_capabilities"},
                    )
                    result = await session.call_tool("get_image_capabilities", {})
                    self.assertFalse(result.isError)
                    text = "\n".join(
                        item.text for item in result.content if item.type == "text"
                    )
                    self.assertIn("gpt-image-2", text)
                    self.assertIn("returns_inline_images", text)

        asyncio.run(exercise())

    def test_generate_returns_inline_image_and_saves_file(self) -> None:
        async def exercise(base_url: str, output_dir: str) -> None:
            environment = dict(os.environ)
            environment.update(
                {
                    "FINEROUTER_API_KEY": "test-key",
                    "FINEROUTER_BASE_URL": base_url,
                    "FINEROUTER_IMAGE_OUTPUT_DIR": output_dir,
                }
            )
            parameters = StdioServerParameters(
                command=sys.executable,
                args=["-m", "finerouter_imagegen.mcp_server"],
                env=environment,
            )
            async with stdio_client(parameters) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    result = await session.call_tool(
                        "generate_image",
                        {
                            "prompt": "a cat",
                            "size": "1024x1024",
                            "filename": "cat.png",
                        },
                    )
                    self.assertFalse(result.isError)
                    image_parts = [item for item in result.content if item.type == "image"]
                    self.assertEqual(len(image_parts), 1)
                    self.assertEqual(
                        base64.b64decode(image_parts[0].data),
                        PNG_BYTES,
                    )

        with image_api_stub() as base_url, tempfile.TemporaryDirectory() as temporary:
            asyncio.run(exercise(base_url, temporary))
            self.assertEqual((Path(temporary) / "cat.png").read_bytes(), PNG_BYTES)

    def test_invalid_output_parent_fails_before_http_request(self) -> None:
        async def exercise(base_url: str, output_dir: str) -> None:
            environment = dict(os.environ)
            environment.update(
                {
                    "FINEROUTER_API_KEY": "test-key",
                    "FINEROUTER_BASE_URL": base_url,
                    "FINEROUTER_IMAGE_OUTPUT_DIR": output_dir,
                }
            )
            parameters = StdioServerParameters(
                command=sys.executable,
                args=["-m", "finerouter_imagegen.mcp_server"],
                env=environment,
            )
            async with stdio_client(parameters) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    result = await session.call_tool(
                        "generate_image",
                        {"prompt": "a cat", "filename": "cat.png"},
                    )
                    self.assertTrue(result.isError)

        with image_api_stub() as base_url, tempfile.TemporaryDirectory() as temporary:
            output_parent = Path(temporary) / "not-a-directory"
            output_parent.write_text("occupied", encoding="utf-8")
            asyncio.run(exercise(base_url, str(output_parent)))
            self.assertEqual(ImageApiHandler.received_paths, [])


if __name__ == "__main__":
    unittest.main()
