"""Non-destructive image output and optional downscaling."""

from __future__ import annotations

import errno
import os
import re
import secrets
import stat
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Literal

from .client import ImageResponse
from .validation import normalize_output_format


ConflictMode = Literal["error", "overwrite", "version"]


def default_mcp_output_dir() -> Path:
    configured = os.getenv("FINEROUTER_IMAGE_OUTPUT_DIR")
    if configured:
        return Path(configured).expanduser()
    codex_home = Path(os.getenv("CODEX_HOME", str(Path.home() / ".codex"))).expanduser()
    return codex_home / "generated_images" / "finerouter-imagegen"


def slugify(value: str, *, limit: int = 48) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:limit] or "image"


def build_output_paths(
    *,
    count: int,
    output_format: str,
    out: str | Path | None = None,
    out_dir: str | Path | None = None,
    filename: str | None = None,
    default_dir: str | Path | None = None,
    default_stem: str | None = None,
) -> list[Path]:
    output_format = normalize_output_format(output_format)
    extension = f".{output_format}"
    if count < 1:
        raise ValueError("count must be at least one")

    if out_dir is not None and filename is None and default_stem is None:
        directory = Path(out_dir).expanduser()
        return [directory / f"image_{index}{extension}" for index in range(1, count + 1)]

    if out_dir is not None or filename is not None or out is None:
        directory = Path(out_dir or default_dir or default_mcp_output_dir()).expanduser()
        stem = filename or default_stem
        if not stem:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            stem = f"image-{stamp}"
        base = directory / Path(stem).name
    else:
        base = Path(out).expanduser()
        if base.exists() and base.is_dir():
            base = base / "image"

    base = base.with_suffix(extension)
    if count == 1:
        return [base]
    return [base.with_name(f"{base.stem}-{index}{extension}") for index in range(1, count + 1)]


def save_response(
    response: ImageResponse,
    paths: list[Path],
    *,
    conflict: ConflictMode = "error",
) -> list[Path]:
    if len(paths) < len(response.images):
        raise ValueError("not enough output paths for returned images")
    selected = paths[: len(response.images)]
    prepare_output_paths(selected, conflict=conflict)

    written: list[Path] = []
    for image, path in zip(response.images, selected, strict=True):
        if conflict == "version":
            path = _write_versioned(path, image.data)
        elif conflict == "error":
            _write_atomic(path, image.data, replace=False)
        else:
            _write_atomic(path, image.data, replace=True)
        written.append(path.resolve())
    return written


def write_downscaled_copies(
    response: ImageResponse,
    source_paths: list[Path],
    *,
    max_dimension: int,
    suffix: str = "-web",
    conflict: ConflictMode = "error",
) -> list[Path]:
    if max_dimension < 1:
        raise ValueError("max_dimension must be at least one")
    if suffix and not suffix.startswith(("-", "_")):
        suffix = f"-{suffix}"
    targets = [
        source.with_name(f"{source.stem}{suffix}{source.suffix}")
        for source in source_paths
    ]
    prepare_output_paths(targets, conflict=conflict)
    outputs: list[Path] = []
    for image, target in zip(response.images, targets, strict=True):
        data = _downscale(
            image.data,
            max_dimension=max_dimension,
            output_format=image.extension,
        )
        if conflict == "version":
            target = _write_versioned(target, data)
        else:
            _write_atomic(target, data, replace=conflict == "overwrite")
        outputs.append(target.resolve())
    return outputs


def prepare_output_paths(
    paths: list[Path],
    *,
    conflict: ConflictMode,
) -> None:
    if conflict not in {"error", "overwrite", "version"}:
        raise ValueError(f"unknown conflict mode: {conflict}")
    parents: set[Path] = set()
    for path in paths:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except (FileExistsError, NotADirectoryError) as exc:
            raise NotADirectoryError(
                f"output parent is not a directory: {path.parent}"
            ) from exc
        if not path.parent.is_dir():
            raise NotADirectoryError(
                f"output parent is not a directory: {path.parent}"
            )
        parents.add(path.parent.resolve())
        if conflict == "error" and os.path.lexists(path):
            raise FileExistsError(f"output already exists: {path}")
        if conflict == "overwrite" and os.path.lexists(path):
            if not stat.S_ISREG(path.lstat().st_mode):
                raise FileExistsError(
                    f"refusing to overwrite non-regular output: {path}"
                )
    for parent in parents:
        _probe_output_parent(parent, replace=conflict == "overwrite")


def _probe_output_parent(parent: Path, *, replace: bool) -> None:
    token = f"{os.getpid()}-{secrets.token_hex(8)}"
    source = parent / f".finerouter-imagegen-probe-{token}.tmp"
    published = parent / f".finerouter-imagegen-probe-{token}.publish"
    failure: OSError | None = None
    try:
        with source.open("xb") as handle:
            handle.write(b"\0")
            handle.flush()
            os.fsync(handle.fileno())
        if replace:
            os.replace(source, published)
        else:
            os.link(source, published)
    except OSError as exc:
        failure = exc
        raise OSError(
            exc.errno or errno.EIO,
            "output parent is not writable or does not support atomic "
            f"publishing: {parent}",
        ) from exc
    finally:
        cleanup_error: OSError | None = None
        for probe in (source, published):
            try:
                probe.unlink(missing_ok=True)
            except OSError as exc:
                cleanup_error = exc
        if failure is None and cleanup_error is not None:
            raise cleanup_error


def _write_versioned(path: Path, data: bytes) -> Path:
    version = 1
    while True:
        candidate = (
            path
            if version == 1
            else path.with_name(f"{path.stem}-v{version}{path.suffix}")
        )
        try:
            _write_atomic(candidate, data, replace=False)
            return candidate
        except FileExistsError:
            version += 1


def _write_atomic(path: Path, data: bytes, *, replace: bool) -> None:
    temporary = path.with_name(
        f".{path.name}.tmp-{os.getpid()}-{secrets.token_hex(8)}"
    )
    try:
        with temporary.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if replace:
            os.replace(temporary, path)
        else:
            # Linking publishes the complete file without overwriting a path that
            # another process may have created since the preflight check.
            os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _downscale(data: bytes, *, max_dimension: int, output_format: str) -> bytes:
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("downscaling requires Pillow") from exc

    with Image.open(BytesIO(data)) as image:
        image.load()
        width, height = image.size
        scale = min(1.0, max_dimension / max(width, height))
        target_size = (
            max(1, round(width * scale)),
            max(1, round(height * scale)),
        )
        resized = (
            image
            if target_size == image.size
            else image.resize(target_size, Image.Resampling.LANCZOS)
        )
        normalized = normalize_output_format(output_format)
        if normalized == "jpeg":
            if resized.mode in {"RGBA", "LA"}:
                background = Image.new("RGB", resized.size, "white")
                alpha = resized.convert("RGBA").getchannel("A")
                background.paste(resized.convert("RGBA"), mask=alpha)
                resized = background
            else:
                resized = resized.convert("RGB")
        output = BytesIO()
        resized.save(output, format=normalized.upper())
        return output.getvalue()
