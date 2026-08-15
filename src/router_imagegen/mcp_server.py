"""STDIO MCP server that returns provider-generated images as image content."""

from __future__ import annotations

import base64
import json
import logging
import os
import warnings
from pathlib import Path
from typing import Any

warnings.filterwarnings(
    "ignore",
    message=r"Field 'lifespan' has an incomplete definition.*",
    module=r"pydantic_settings\.sources\.utils",
)

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, ImageContent, TextContent

from .client import RouterImageClient, ImageResponse
from .outputs import build_output_paths, prepare_output_paths, save_response, slugify
from .validation import (
    DEFAULT_MODEL,
    DEFAULT_OUTPUT_FORMAT,
    DEFAULT_QUALITY,
    DEFAULT_SIZE,
    compact_dict,
)


SERVER_INSTRUCTIONS = (
    "Generate and edit bitmap images through the provider selected in the base Codex user "
    "configuration. Prefer generate_image for new assets and edit_image when any supplied "
    "image must be changed or preserved. Each successful call returns real MCP image "
    "content and saves a non-destructive local copy. Describe every input image's role in "
    "the prompt, repeat edit invariants, and use one call per distinct asset. Never "
    "substitute the host's built-in image_gen for these tools."
)
MAX_INLINE_IMAGE_BYTES = 64 * 1024 * 1024

server = FastMCP("router-imagegen", instructions=SERVER_INSTRUCTIONS)


@server.tool()
def generate_image(
    prompt: str,
    model: str | None = None,
    size: str = DEFAULT_SIZE,
    quality: str = DEFAULT_QUALITY,
    n: int = 1,
    background: str | None = None,
    output_format: str = DEFAULT_OUTPUT_FORMAT,
    output_compression: int | None = None,
    moderation: str | None = None,
    output_dir: str | None = None,
    filename: str | None = None,
) -> CallToolResult:
    """Generate one or more variants of one prompt and return inline images.

    Use n only for variants of the same prompt. Call the tool separately for distinct assets.
    output_dir and filename are optional; existing files are versioned, never overwritten.
    """
    effective_model = model or os.getenv("ROUTER_IMAGE_MODEL", DEFAULT_MODEL)
    client = RouterImageClient()
    planned_paths = build_output_paths(
        count=n,
        output_format=output_format,
        out_dir=output_dir,
        filename=filename,
        default_stem=slugify(prompt),
    )
    prepare_output_paths(planned_paths, conflict="version")
    response = client.generate(
        prompt=prompt,
        model=effective_model,
        size=size,
        quality=quality,
        n=n,
        background=background,
        output_format=output_format,
        output_compression=output_compression,
        moderation=moderation,
    )
    paths = build_output_paths(
        count=len(response.images),
        output_format=response.images[0].extension,
        out_dir=output_dir,
        filename=filename,
        default_stem=slugify(prompt),
    )
    written = save_response(response, paths, conflict="version")
    return _tool_result("generate", response, written)


@server.tool()
def edit_image(
    prompt: str,
    images: list[str],
    mask: str | None = None,
    model: str | None = None,
    size: str = DEFAULT_SIZE,
    quality: str = DEFAULT_QUALITY,
    n: int = 1,
    background: str | None = None,
    output_format: str = DEFAULT_OUTPUT_FORMAT,
    output_compression: int | None = None,
    input_fidelity: str | None = None,
    moderation: str | None = None,
    output_dir: str | None = None,
    filename: str | None = None,
) -> CallToolResult:
    """Edit or composite one to sixteen local images and return inline images.

    List images in meaningful order and identify each image's role in prompt. If supplied,
    mask applies to the first image. Existing outputs are versioned, never overwritten.
    """
    effective_model = model or os.getenv("ROUTER_IMAGE_MODEL", DEFAULT_MODEL)
    client = RouterImageClient()
    first_stem = Path(images[0]).stem if images else "image"
    planned_paths = build_output_paths(
        count=n,
        output_format=output_format,
        out_dir=output_dir,
        filename=filename,
        default_stem=f"{slugify(first_stem)}-edited",
    )
    prepare_output_paths(planned_paths, conflict="version")
    response = client.edit(
        prompt=prompt,
        images=images,
        mask=mask,
        model=effective_model,
        size=size,
        quality=quality,
        n=n,
        background=background,
        output_format=output_format,
        output_compression=output_compression,
        input_fidelity=input_fidelity,
        moderation=moderation,
    )
    paths = build_output_paths(
        count=len(response.images),
        output_format=response.images[0].extension,
        out_dir=output_dir,
        filename=filename,
        default_stem=f"{slugify(first_stem)}-edited",
    )
    written = save_response(response, paths, conflict="version")
    return _tool_result("edit", response, written)


@server.tool()
def get_image_capabilities() -> dict[str, Any]:
    """Return supported operations and the active provider-backed defaults."""
    client = RouterImageClient()
    return {
        "operations": ["generate_image", "edit_image"],
        "provider": client.provider_id,
        "base_url": client.base_url,
        "credential_configured": bool(client.api_key),
        "credential_source": client.api_key_source,
        "default_model": os.getenv("ROUTER_IMAGE_MODEL", DEFAULT_MODEL),
        "default_size": DEFAULT_SIZE,
        "default_quality": DEFAULT_QUALITY,
        "formats": ["png", "jpeg", "webp"],
        "max_input_images": 16,
        "max_variants_per_call": 10,
        "supports_mask": True,
        "returns_inline_images": True,
        "max_inline_image_bytes_per_result": MAX_INLINE_IMAGE_BYTES,
    }


def _tool_result(
    operation: str,
    response: ImageResponse,
    paths: list[Path],
) -> CallToolResult:
    content: list[ImageContent | TextContent] = []
    inline_bytes = 0
    omitted_outputs: list[str] = []
    for image, path in zip(response.images, paths, strict=True):
        if inline_bytes + len(image.data) > MAX_INLINE_IMAGE_BYTES:
            omitted_outputs.append(str(path))
            continue
        content.append(
            ImageContent(
                type="image",
                data=base64.b64encode(image.data).decode("ascii"),
                mimeType=image.mime_type,
            )
        )
        inline_bytes += len(image.data)
    metadata = compact_dict(
        {
            "operation": operation,
            "model": response.model,
            "request_id": response.request_id,
            "created": response.created,
            "outputs": [str(path) for path in paths],
            "inline_images": len(response.images) - len(omitted_outputs),
            "inline_omitted_outputs": omitted_outputs or None,
            "usage": response.usage or None,
        }
    )
    content.append(
        TextContent(
            type="text",
            text=json.dumps(metadata, ensure_ascii=False),
        )
    )
    return CallToolResult(content=content)


def main() -> None:
    logging.getLogger("mcp.server.lowlevel.server").setLevel(logging.WARNING)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
