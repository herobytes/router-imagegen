"""Validation shared by the CLI, MCP server, and HTTP client."""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError


DEFAULT_MODEL = "gpt-image-2"
DEFAULT_SIZE = "auto"
DEFAULT_QUALITY = "medium"
DEFAULT_OUTPUT_FORMAT = "png"
DEFAULT_TIMEOUT = 360.0
DEFAULT_MAX_ATTEMPTS = 1
MAX_IMAGE_BYTES = 50 * 1024 * 1024
MAX_IMAGE_PIXELS = 100_000_000
MAX_INPUT_IMAGES = 16
MAX_BATCH_JOBS = 500

GPT_IMAGE_2_MIN_PIXELS = 655_360
GPT_IMAGE_2_MAX_PIXELS = 8_294_400
GPT_IMAGE_2_MAX_EDGE = 3840
GPT_IMAGE_2_MAX_RATIO = 3.0

LEGACY_SIZES = {"1024x1024", "1536x1024", "1024x1536", "auto"}
QUALITIES = {"low", "medium", "high", "auto"}
BACKGROUNDS = {"transparent", "opaque", "auto"}
OUTPUT_FORMATS = {"png", "jpeg", "webp"}
INPUT_FIDELITIES = {"low", "high"}
MODERATION_LEVELS = {"auto", "low"}
INPUT_IMAGE_FORMATS = {"PNG", "JPEG", "WEBP"}
IMAGE_MIME_TYPES = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
}


@dataclass(frozen=True)
class ImageInfo:
    format: str
    mime_type: str
    width: int
    height: int
    has_alpha: bool


def normalize_output_format(value: str | None) -> str:
    if value is not None and not isinstance(value, str):
        raise ValueError("output_format must be a string")
    normalized = (value or DEFAULT_OUTPUT_FORMAT).lower()
    if normalized == "jpg":
        normalized = "jpeg"
    if normalized not in OUTPUT_FORMATS:
        raise ValueError("output_format must be png, jpeg, jpg, or webp")
    return normalized


def validate_size(size: str, model: str) -> None:
    if model.startswith("gpt-image-") and not is_gpt_image_2_model(model):
        if size not in LEGACY_SIZES:
            raise ValueError(
                "size must be 1024x1024, 1536x1024, 1024x1536, or auto "
                "for this GPT Image model"
            )
        return

    if not is_gpt_image_2_model(model):
        if size == "auto" or re.fullmatch(r"[1-9][0-9]*x[1-9][0-9]*", size):
            return
        raise ValueError(
            "size must be auto or WIDTHxHEIGHT for a provider-specific image model"
        )

    if size == "auto":
        return
    match = re.fullmatch(r"([1-9][0-9]*)x([1-9][0-9]*)", size)
    if not match:
        raise ValueError("size must be auto or WIDTHxHEIGHT")
    width, height = int(match.group(1)), int(match.group(2))
    long_edge, short_edge = max(width, height), min(width, height)
    pixels = width * height
    if long_edge > GPT_IMAGE_2_MAX_EDGE:
        raise ValueError("gpt-image-2 maximum edge is 3840px")
    if width % 16 or height % 16:
        raise ValueError("gpt-image-2 width and height must be multiples of 16px")
    if long_edge / short_edge > GPT_IMAGE_2_MAX_RATIO:
        raise ValueError("gpt-image-2 aspect ratio must not exceed 3:1")
    if not GPT_IMAGE_2_MIN_PIXELS <= pixels <= GPT_IMAGE_2_MAX_PIXELS:
        raise ValueError(
            "gpt-image-2 total pixels must be between 655360 and 8294400"
        )


def validate_request_options(
    *,
    model: str,
    n: int,
    size: str,
    quality: str,
    background: str | None,
    output_format: str,
    output_compression: int | None,
    moderation: str | None,
    input_fidelity: str | None = None,
) -> None:
    if not isinstance(model, str) or not model:
        raise ValueError("model must be a non-empty string")
    if isinstance(n, bool) or not isinstance(n, int):
        raise ValueError("n must be an integer")
    if not isinstance(size, str):
        raise ValueError("size must be a string")
    if not isinstance(quality, str):
        raise ValueError("quality must be a string")
    if background is not None and not isinstance(background, str):
        raise ValueError("background must be a string")
    if moderation is not None and not isinstance(moderation, str):
        raise ValueError("moderation must be a string")
    if input_fidelity is not None and not isinstance(input_fidelity, str):
        raise ValueError("input_fidelity must be a string")
    if output_compression is not None and (
        isinstance(output_compression, bool) or not isinstance(output_compression, int)
    ):
        raise ValueError("output_compression must be an integer")
    if not 1 <= n <= 10:
        raise ValueError("n must be between 1 and 10")
    validate_size(size, model)
    if quality not in QUALITIES:
        raise ValueError("quality must be low, medium, high, or auto")
    if background is not None and background not in BACKGROUNDS:
        raise ValueError("background must be transparent, opaque, or auto")
    if output_compression is not None and not 0 <= output_compression <= 100:
        raise ValueError("output_compression must be between 0 and 100")
    if output_compression is not None and output_format == "png":
        raise ValueError("output_compression is only supported for jpeg or webp")
    if moderation is not None and moderation not in MODERATION_LEVELS:
        raise ValueError("moderation must be auto or low")
    if input_fidelity is not None and input_fidelity not in INPUT_FIDELITIES:
        raise ValueError("input_fidelity must be low or high")
    if background == "transparent" and output_format not in {"png", "webp"}:
        raise ValueError("transparent output requires png or webp")
    if is_gpt_image_2_model(model):
        if background == "transparent":
            raise ValueError(
                "gpt-image-2 does not support background=transparent; use a "
                "selected provider model that supports transparency"
            )
        if input_fidelity is not None:
            raise ValueError(
                "gpt-image-2 always uses high input fidelity and does not accept "
                "input_fidelity"
            )


def is_gpt_image_2_model(model: str) -> bool:
    return model == "gpt-image-2" or model.startswith("gpt-image-2-")


def validate_input_images(
    images: list[str | Path],
    mask: str | Path | None = None,
) -> list[Path]:
    if not images:
        raise ValueError("at least one input image is required")
    if len(images) > MAX_INPUT_IMAGES:
        raise ValueError(f"at most {MAX_INPUT_IMAGES} input images are supported")
    paths = [_validate_file(path, "input image") for path in images]
    first_info = inspect_image_file(paths[0], "input image")
    for path in paths[1:]:
        inspect_image_file(path, "input image")
    if mask is not None:
        mask_path = _validate_file(mask, "mask")
        mask_info = inspect_image_file(mask_path, "mask")
        if mask_info.format != "PNG":
            raise ValueError("mask must be a PNG image with an alpha channel")
        if (mask_info.width, mask_info.height) != (
            first_info.width,
            first_info.height,
        ):
            raise ValueError("mask and the first input image must have identical dimensions")
        if not mask_info.has_alpha:
            raise ValueError("mask must include an alpha channel")
    return paths


def _validate_file(value: str | Path, label: str) -> Path:
    path = Path(value).expanduser()
    if _contains_symlink(path):
        raise ValueError(f"{label} must not be a symbolic link: {path}")
    if not path.is_file():
        raise ValueError(f"{label} does not exist or is not a file: {path}")
    size = path.stat().st_size
    if size == 0:
        raise ValueError(f"{label} is empty: {path}")
    if size > MAX_IMAGE_BYTES:
        raise ValueError(f"{label} exceeds the 50MB API limit: {path}")
    return path


def inspect_image_file(path: Path, label: str = "image") -> ImageInfo:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as image:
                info = _image_info(image, label)
                image.verify()
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        UnidentifiedImageError,
        ValueError,
    ) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith(label):
            raise
        raise ValueError(f"{label} is not a valid PNG, JPEG, or WebP image: {path}") from exc
    return info


def inspect_image_bytes(data: bytes, label: str = "image result") -> ImageInfo:
    if not data:
        raise ValueError(f"{label} is empty")
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(f"{label} exceeds the 50MB image limit")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                info = _image_info(image, label)
                image.verify()
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        UnidentifiedImageError,
        ValueError,
    ) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith(label):
            raise
        raise ValueError(f"{label} is not a valid PNG, JPEG, or WebP image") from exc
    return info


def _image_info(image: Image.Image, label: str) -> ImageInfo:
    image_format = (image.format or "").upper()
    if image_format not in INPUT_IMAGE_FORMATS:
        raise ValueError(f"{label} format must be PNG, JPEG, or WebP")
    width, height = image.size
    if width < 1 or height < 1 or width * height > MAX_IMAGE_PIXELS:
        raise ValueError(f"{label} dimensions are invalid or exceed 100 megapixels")
    return ImageInfo(
        format=image_format,
        mime_type=IMAGE_MIME_TYPES[image_format],
        width=width,
        height=height,
        has_alpha="A" in image.getbands(),
    )


def _contains_symlink(path: Path) -> bool:
    return path.is_symlink()


def compact_dict(values: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value is not None}
