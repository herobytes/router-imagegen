from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tests.http_stub import PNG_BYTES, ImageApiHandler, image_api_stub
from tests.config_helpers import write_codex_config


def mcp_environment(codex_home: str) -> dict[str, str]:
    core_names = (
        "HOME",
        "PATH",
        "PYTHONPATH",
        "SYSTEMROOT",
        "WINDIR",
        "TMP",
        "TEMP",
        "TMPDIR",
    )
    environment = {name: os.environ[name] for name in core_names if name in os.environ}
    environment["CODEX_HOME"] = codex_home
    return environment


class McpStdioTests(unittest.TestCase):
    def test_stdio_handshake_lists_and_calls_tools(self) -> None:
        async def exercise(codex_home: str) -> None:
            environment = mcp_environment(codex_home)
            parameters = StdioServerParameters(
                command=sys.executable,
                args=["-m", "router_imagegen.mcp_server"],
                env=environment,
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
                    tools = {tool.name: tool for tool in listed.tools}
                    for name in ("generate_image", "edit_image"):
                        properties = tools[name].inputSchema.get("properties", {})
                        self.assertNotIn("moderation", properties)
                        self.assertEqual(
                            set(properties["model_profile"]["enum"]),
                            {"auto", "speed", "precision"},
                        )
                    result = await session.call_tool("get_image_capabilities", {})
                    self.assertFalse(result.isError)
                    text = "\n".join(
                        item.text for item in result.content if item.type == "text"
                    )
                    self.assertIn("gpt-image-2.5-flare", text)
                    self.assertIn("gpt-image-2.5-sunburst", text)
                    self.assertIn("returns_inline_images", text)
                    self.assertIn("experimental_bearer_token", text)
                    self.assertNotIn("stdio-test-secret", text)

        with tempfile.TemporaryDirectory() as temporary:
            write_codex_config(temporary, token="stdio-test-secret")
            asyncio.run(exercise(temporary))

    def test_missing_selected_provider_returns_secret_safe_tool_error(self) -> None:
        async def exercise(codex_home: str, output_dir: str) -> None:
            environment = mcp_environment(codex_home)
            parameters = StdioServerParameters(
                command=sys.executable,
                args=["-m", "router_imagegen.mcp_server"],
                env=environment,
            )
            async with stdio_client(parameters) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    result = await session.call_tool(
                        "generate_image",
                        {"prompt": "a cat", "output_dir": output_dir},
                    )
                    self.assertTrue(result.isError)
                    text = "\n".join(
                        item.text for item in result.content if item.type == "text"
                    )
                    self.assertIn("not defined under model_providers", text)
                    self.assertNotIn("must-not-leak", text)

        with (
            tempfile.TemporaryDirectory() as codex_home,
            tempfile.TemporaryDirectory() as output_dir,
        ):
            config = Path(codex_home) / "config.toml"
            config.write_text(
                'model_provider = "missing"\n'
                '[model_providers.other]\n'
                'base_url = "https://images.example/v1"\n'
                'experimental_bearer_token = "must-not-leak"\n',
                encoding="utf-8",
            )
            asyncio.run(exercise(codex_home, output_dir))

    def test_generate_returns_inline_image_and_saves_file(self) -> None:
        async def exercise(codex_home: str, output_dir: str) -> None:
            environment = mcp_environment(codex_home)
            parameters = StdioServerParameters(
                command=sys.executable,
                args=["-m", "router_imagegen.mcp_server"],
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
                            "output_dir": output_dir,
                        },
                    )
                    self.assertFalse(result.isError)
                    image_parts = [item for item in result.content if item.type == "image"]
                    self.assertEqual(len(image_parts), 1)
                    self.assertEqual(
                        base64.b64decode(image_parts[0].data),
                        PNG_BYTES,
                    )

        with (
            image_api_stub() as base_url,
            tempfile.TemporaryDirectory() as codex_home,
            tempfile.TemporaryDirectory() as output_dir,
        ):
            write_codex_config(codex_home, base_url=base_url)
            asyncio.run(exercise(codex_home, output_dir))
            self.assertEqual((Path(output_dir) / "cat.png").read_bytes(), PNG_BYTES)
            request = json.loads(ImageApiHandler.received_bodies[0])
            self.assertEqual(request["model"], "gpt-image-2.5-flare")
            self.assertEqual(request["prompt"], "a cat")

    def test_invalid_output_parent_fails_before_http_request(self) -> None:
        async def exercise(codex_home: str, output_dir: str) -> None:
            environment = mcp_environment(codex_home)
            parameters = StdioServerParameters(
                command=sys.executable,
                args=["-m", "router_imagegen.mcp_server"],
                env=environment,
            )
            async with stdio_client(parameters) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    result = await session.call_tool(
                        "generate_image",
                        {
                            "prompt": "a cat",
                            "filename": "cat.png",
                            "output_dir": output_dir,
                        },
                    )
                    self.assertTrue(result.isError)

        with (
            image_api_stub() as base_url,
            tempfile.TemporaryDirectory() as codex_home,
            tempfile.TemporaryDirectory() as temporary,
        ):
            write_codex_config(codex_home, base_url=base_url)
            output_parent = Path(temporary) / "not-a-directory"
            output_parent.write_text("occupied", encoding="utf-8")
            asyncio.run(exercise(codex_home, str(output_parent)))
            self.assertEqual(ImageApiHandler.received_paths, [])


if __name__ == "__main__":
    unittest.main()
