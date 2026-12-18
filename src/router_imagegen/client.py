"""OpenAI-compatible image HTTP client for the active Codex provider."""

from __future__ import annotations

import base64
import ipaddress
import json
import os
import secrets
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from email.message import Message
from pathlib import Path
from typing import Any, Iterator

from .codex_config import load_codex_provider_config
from .validation import (
    DEFAULT_MAX_ATTEMPTS,
    DEFAULT_EDIT_QUALITY,
    DEFAULT_MODEL_PROFILE,
    DEFAULT_OUTPUT_FORMAT,
    DEFAULT_QUALITY,
    DEFAULT_SIZE,
    DEFAULT_TIMEOUT,
    compact_dict,
    inspect_image_bytes,
    inspect_image_file,
    normalize_output_format,
    resolve_image_model,
    validate_input_images,
    validate_request_options,
)


USER_AGENT = "router-imagegen/0.5.0"
FILE_CHUNK_SIZE = 1024 * 1024
MAX_RESPONSE_BODY_BYTES = 128 * 1024 * 1024
MAX_ERROR_BODY_BYTES = 1024 * 1024
MAX_DECODED_IMAGE_BYTES = 96 * 1024 * 1024
MAX_RETURNED_IMAGES = 10


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Keep bearer credentials on the configured image API endpoint."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Message,
        newurl: str,
    ) -> None:
        del req, fp, code, msg, headers, newurl
        return None


class ImageGenerationError(RuntimeError):
    """Raised for transport errors and invalid provider responses."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.request_id = request_id


@dataclass(frozen=True)
class ImageData:
    data: bytes
    mime_type: str
    extension: str
    revised_prompt: str | None = None


@dataclass(frozen=True)
class ImageResponse:
    images: list[ImageData]
    model: str
    created: int | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    request_id: str | None = None


def normalize_base_url(value: str) -> str:
    raw = value.strip().rstrip("/")
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("provider base_url must be an absolute http(s) URL")
    if parsed.username or parsed.password:
        raise ValueError("provider base_url must not contain embedded credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("provider base_url must not contain a query or fragment")
    if parsed.scheme == "http" and not _is_loopback_host(parsed.hostname):
        raise ValueError("provider base_url must use HTTPS except for loopback testing")
    path = parsed.path.rstrip("/")
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def _is_loopback_host(hostname: str | None) -> bool:
    if not hostname:
        return False
    if hostname.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


class MultipartBody:
    """Re-iterable multipart request body that streams file contents."""

    def __init__(
        self,
        fields: list[tuple[str, str]],
        files: list[tuple[str, Path]],
    ) -> None:
        self.boundary = "----router-imagegen-" + secrets.token_hex(16)
        self._parts: list[bytes | Path] = []

        for name, value in fields:
            self._parts.append(
                (
                    f"--{self.boundary}\r\n"
                    f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                    f"{value}\r\n"
                ).encode("utf-8")
            )

        for name, path in files:
            info = inspect_image_file(path, "multipart image")
            safe_name = (
                path.name.replace('"', "_").replace("\r", "_").replace("\n", "_")
            )
            self._parts.append(
                (
                    f"--{self.boundary}\r\n"
                    f'Content-Disposition: form-data; name="{name}"; '
                    f'filename="{safe_name}"\r\n'
                    f"Content-Type: {info.mime_type}\r\n\r\n"
                ).encode("utf-8")
            )
            self._parts.append(path)
            self._parts.append(b"\r\n")

        self._parts.append(f"--{self.boundary}--\r\n".encode("utf-8"))
        self.content_length = sum(
            part.stat().st_size if isinstance(part, Path) else len(part)
            for part in self._parts
        )

    def __iter__(self) -> Iterator[bytes]:
        for part in self._parts:
            if isinstance(part, Path):
                with part.open("rb") as handle:
                    while chunk := handle.read(FILE_CHUNK_SIZE):
                        yield chunk
            else:
                yield part


def encode_multipart(
    fields: list[tuple[str, str]],
    files: list[tuple[str, Path]],
) -> tuple[MultipartBody, str]:
    body = MultipartBody(fields, files)
    return body, f"multipart/form-data; boundary={body.boundary}"


class RouterImageClient:
    """Image client for the provider selected in the base Codex user config."""

    def __init__(
        self,
        *,
        codex_config: str | Path | None = None,
        timeout: float | None = None,
        max_attempts: int | None = None,
    ) -> None:
        provider = load_codex_provider_config(codex_config)
        self.api_key = provider.bearer_token
        self.api_key_source = provider.credential_source
        self.provider_id = provider.provider_id
        self.codex_config_path = provider.config_path
        self.base_url = normalize_base_url(provider.base_url)
        self.timeout = _positive_float(
            timeout,
            os.getenv("ROUTER_IMAGE_TIMEOUT"),
            DEFAULT_TIMEOUT,
            "timeout",
        )
        self.max_attempts = _bounded_int(
            max_attempts,
            os.getenv("ROUTER_IMAGE_MAX_ATTEMPTS"),
            DEFAULT_MAX_ATTEMPTS,
            "max_attempts",
            1,
            3,
        )
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ssl.create_default_context()),
            _NoRedirectHandler(),
        )

    def endpoint(self, operation: str) -> str:
        if operation not in {"generations", "edits"}:
            raise ValueError(f"unknown image operation: {operation}")
        return f"{self.base_url}/images/{operation}"

    def build_generate_payload(
        self,
        *,
        prompt: str,
        model: str | None = None,
        model_profile: str = DEFAULT_MODEL_PROFILE,
        n: int = 1,
        size: str = DEFAULT_SIZE,
        quality: str = DEFAULT_QUALITY,
        background: str | None = None,
        output_format: str = DEFAULT_OUTPUT_FORMAT,
        output_compression: int | None = None,
    ) -> dict[str, Any]:
        model = resolve_image_model(
            "generate",
            requested_model=model,
            configured_model=os.getenv("ROUTER_IMAGE_MODEL"),
            model_profile=model_profile,
        )
        prompt = prompt.strip()
        if not prompt:
            raise ValueError("prompt must not be empty")
        output_format = normalize_output_format(output_format)
        validate_request_options(
            model=model,
            n=n,
            size=size,
            quality=quality,
            background=background,
            output_format=output_format,
            output_compression=output_compression,
        )
        return compact_dict(
            {
                "model": model,
                "prompt": prompt,
                "n": n,
                "size": size,
                "quality": quality,
                "background": background,
                "output_format": output_format,
                "output_compression": output_compression,
            }
        )

    def generate(self, **kwargs: Any) -> ImageResponse:
        payload = self.build_generate_payload(**kwargs)
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        response, headers = self._post(
            self.endpoint("generations"), body, "application/json"
        )
        return self._parse_image_response(
            response,
            headers,
            model=str(payload["model"]),
        )

    def build_edit_request(
        self,
        *,
        prompt: str,
        images: list[str | Path],
        mask: str | Path | None = None,
        model: str | None = None,
        model_profile: str = DEFAULT_MODEL_PROFILE,
        n: int = 1,
        size: str = DEFAULT_SIZE,
        quality: str = DEFAULT_EDIT_QUALITY,
        background: str | None = None,
        output_format: str = DEFAULT_OUTPUT_FORMAT,
        output_compression: int | None = None,
        input_fidelity: str | None = None,
    ) -> tuple[MultipartBody, str, dict[str, Any]]:
        model = resolve_image_model(
            "edit",
            requested_model=model,
            configured_model=os.getenv("ROUTER_IMAGE_MODEL"),
            model_profile=model_profile,
        )
        prompt = prompt.strip()
        if not prompt:
            raise ValueError("prompt must not be empty")
        image_paths = validate_input_images(images, mask)
        mask_path = Path(mask).expanduser() if mask is not None else None
        output_format = normalize_output_format(output_format)
        validate_request_options(
            model=model,
            n=n,
            size=size,
            quality=quality,
            background=background,
            output_format=output_format,
            output_compression=output_compression,
            input_fidelity=input_fidelity,
        )
        request_fields = compact_dict(
            {
                "model": model,
                "prompt": prompt,
                "n": n,
                "size": size,
                "quality": quality,
                "background": background,
                "output_format": output_format,
                "output_compression": output_compression,
                "input_fidelity": input_fidelity,
            }
        )
        fields = [(name, str(value)) for name, value in request_fields.items()]
        files = [("image[]", path) for path in image_paths]
        if mask_path is not None:
            files.append(("mask", mask_path))
        body, content_type = encode_multipart(fields, files)
        preview = {
            **request_fields,
            "images": [str(path) for path in image_paths],
            "mask": str(mask_path) if mask_path else None,
        }
        return body, content_type, compact_dict(preview)

    def edit(self, **kwargs: Any) -> ImageResponse:
        body, content_type, preview = self.build_edit_request(**kwargs)
        response, headers = self._post(self.endpoint("edits"), body, content_type)
        return self._parse_image_response(
            response,
            headers,
            model=str(preview["model"]),
        )

    def _post(
        self,
        url: str,
        body: bytes | MultipartBody,
        content_type: str,
    ) -> tuple[dict[str, Any], Message]:
        if not self.api_key:
            raise ImageGenerationError(
                "the configured Codex provider has no bearer credential"
            )
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "Content-Type": content_type,
            "Idempotency-Key": f"router-imagegen-{secrets.token_hex(16)}",
            "User-Agent": USER_AGENT,
        }
        if isinstance(body, MultipartBody):
            headers["Content-Length"] = str(body.content_length)
        last_error: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            request = urllib.request.Request(
                url,
                data=body,  # type: ignore[arg-type]
                headers=headers,
                method="POST",
            )
            try:
                with self._opener.open(
                    request,
                    timeout=self.timeout,
                ) as response:
                    raw = _read_limited(
                        response,
                        MAX_RESPONSE_BODY_BYTES,
                        "provider response",
                    )
                    return _decode_json(raw, response.headers), response.headers
            except urllib.error.HTTPError as exc:
                if 300 <= exc.code < 400:
                    raise ImageGenerationError(
                        "provider returned a redirect; refusing to forward API "
                        "credentials to another URL",
                        status=exc.code,
                        request_id=_request_id(exc.headers),
                    ) from None
                try:
                    raw = _read_limited(
                        exc, MAX_ERROR_BODY_BYTES, "provider error response"
                    )
                except ImageGenerationError:
                    raw = b""
                request_id = _request_id(exc.headers)
                if _retryable_status(exc.code) and attempt < self.max_attempts:
                    time.sleep(_retry_delay(attempt, exc.headers))
                    continue
                error = _http_error(exc.code, raw, request_id)
                raise ImageGenerationError(
                    self._redact(str(error)),
                    status=error.status,
                    request_id=error.request_id,
                ) from None
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                last_error = exc
                if attempt < self.max_attempts:
                    time.sleep(min(60.0, 2.0**attempt))
                    continue
                reason = getattr(exc, "reason", exc)
                raise ImageGenerationError(
                    self._redact(f"provider request failed: {reason}")
                ) from None
        raise ImageGenerationError(
            self._redact(f"provider request failed: {last_error}")
        )

    def _parse_image_response(
        self,
        payload: dict[str, Any],
        headers: Message,
        *,
        model: str,
    ) -> ImageResponse:
        if payload.get("error"):
            raise ImageGenerationError(
                self._redact(_error_message(payload["error"])),
                request_id=_request_id(headers),
            )
        items = payload.get("data")
        if not isinstance(items, list) or not items:
            raise ImageGenerationError(
                "provider response did not include a non-empty data array",
                request_id=_request_id(headers),
            )
        if len(items) > MAX_RETURNED_IMAGES:
            raise ImageGenerationError(
                f"provider response exceeded the {MAX_RETURNED_IMAGES}-image limit",
                request_id=_request_id(headers),
            )

        images: list[ImageData] = []
        decoded_bytes = 0
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise ImageGenerationError(f"image result {index} is not an object")
            encoded = item.get("b64_json")
            if not isinstance(encoded, str) or not encoded:
                raise ImageGenerationError(
                    f"image result {index} did not contain b64_json; URL downloads are disabled"
                )
            try:
                raw = base64.b64decode(encoded, validate=True)
            except (ValueError, TypeError) as exc:
                raise ImageGenerationError(
                    f"image result {index} contains invalid base64 data"
                ) from exc
            decoded_bytes += len(raw)
            if decoded_bytes > MAX_DECODED_IMAGE_BYTES:
                raise ImageGenerationError(
                    "provider response images exceeded the 96MB decoded limit"
                )
            try:
                info = inspect_image_bytes(raw, f"image result {index}")
            except ValueError as exc:
                raise ImageGenerationError(str(exc)) from exc
            extension = "jpeg" if info.format == "JPEG" else info.format.lower()
            images.append(
                ImageData(
                    data=raw,
                    mime_type=info.mime_type,
                    extension=extension,
                    revised_prompt=(
                        item.get("revised_prompt")
                        if isinstance(item.get("revised_prompt"), str)
                        else None
                    ),
                )
            )

        usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        return ImageResponse(
            images=images,
            model=model,
            created=payload.get("created") if isinstance(payload.get("created"), int) else None,
            usage=usage,
            request_id=_request_id(headers),
        )

    def _redact(self, message: str) -> str:
        return message.replace(self.api_key, "[REDACTED]") if self.api_key else message


def _read_limited(stream: Any, limit: int, label: str) -> bytes:
    chunks: list[bytes] = []
    remaining = limit + 1
    while remaining:
        chunk = stream.read(min(FILE_CHUNK_SIZE, remaining))
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    data = b"".join(chunks)
    if len(data) > limit:
        raise ImageGenerationError(f"{label} exceeded the {limit // (1024 * 1024)}MB limit")
    return data


def _positive_float(
    explicit: float | None,
    environment: str | None,
    default: float,
    label: str,
) -> float:
    raw: float | str = explicit if explicit is not None else environment or default
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a number") from exc
    if value <= 0:
        raise ValueError(f"{label} must be greater than zero")
    return value


def _bounded_int(
    explicit: int | None,
    environment: str | None,
    default: int,
    label: str,
    minimum: int,
    maximum: int,
) -> int:
    raw: int | str = explicit if explicit is not None else environment or default
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be an integer") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{label} must be between {minimum} and {maximum}")
    return value


def _decode_json(raw: bytes, headers: Message) -> dict[str, Any]:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ImageGenerationError(
            "provider returned a non-JSON response", request_id=_request_id(headers)
        ) from exc
    if not isinstance(payload, dict):
        raise ImageGenerationError(
            "provider returned a JSON value that is not an object",
            request_id=_request_id(headers),
        )
    return payload


def _http_error(status: int, raw: bytes, request_id: str | None) -> ImageGenerationError:
    message = f"provider returned HTTP {status}"
    try:
        payload = json.loads(raw.decode("utf-8"))
        if isinstance(payload, dict) and payload.get("error"):
            message = _error_message(payload["error"])
        elif isinstance(payload, dict) and payload.get("message"):
            message = str(payload["message"])
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass
    return ImageGenerationError(message, status=status, request_id=request_id)


def _error_message(error: object) -> str:
    if isinstance(error, dict):
        for key in ("message", "detail", "code"):
            if error.get(key):
                return str(error[key])
    return str(error)


def _request_id(headers: Message | None) -> str | None:
    if headers is None:
        return None
    return headers.get("x-request-id") or headers.get("request-id")


def _retryable_status(status: int) -> bool:
    return status == 429 or 500 <= status <= 599


def _retry_delay(attempt: int, headers: Message | None) -> float:
    if headers is not None:
        retry_after = headers.get("retry-after")
        if retry_after:
            try:
                return min(60.0, max(0.0, float(retry_after)))
            except ValueError:
                pass
    return min(60.0, 2.0**attempt)
