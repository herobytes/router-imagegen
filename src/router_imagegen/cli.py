"""Command-line interface for provider-routed image generation."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

from .client import RouterImageClient, ImageGenerationError
from .installer import (
    install as install_integration,
    plan_install,
    plan_uninstall,
    uninstall as uninstall_integration,
)
from .outputs import (
    build_output_paths,
    prepare_output_paths,
    save_response,
    slugify,
    write_downscaled_copies,
)
from .prompting import PROMPT_FIELDS, augment_prompt
from .validation import (
    DEFAULT_EDIT_MODEL,
    DEFAULT_EDIT_QUALITY,
    DEFAULT_GENERATE_MODEL,
    DEFAULT_MODEL,
    DEFAULT_MODEL_PROFILE,
    DEFAULT_OUTPUT_FORMAT,
    DEFAULT_QUALITY,
    DEFAULT_SIZE,
    MAX_BATCH_JOBS,
    compact_dict,
    normalize_output_format,
    resolve_image_model,
)


DEFAULT_OUTPUT_PATH = "output/router-imagegen/output.png"
DEFAULT_CONCURRENCY = 5

REQUEST_FIELDS = (
    "model",
    "model_profile",
    "n",
    "size",
    "quality",
    "background",
    "output_format",
    "output_compression",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="router-imagegen",
        description=(
            "Generate or edit images through the provider selected in the base "
            "Codex user configuration using an "
            "OpenAI-compatible Image API."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate", help="Generate one prompt")
    _add_common_arguments(generate)
    generate.set_defaults(handler=_run_generate)

    edit = subparsers.add_parser("edit", help="Edit one or more images")
    _add_common_arguments(edit)
    edit.set_defaults(quality=DEFAULT_EDIT_QUALITY)
    edit.add_argument("--image", action="append", required=True, help="Input image; repeatable")
    edit.add_argument("--mask", help="Optional mask applied to the first input image")
    edit.add_argument("--input-fidelity", choices=["low", "high"])
    edit.set_defaults(handler=_run_edit)

    batch = subparsers.add_parser(
        "generate-batch", help="Generate JSONL prompts concurrently"
    )
    _add_common_arguments(batch, include_prompt=False)
    batch.add_argument("--input", required=True, help="JSONL input path")
    batch.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY)
    batch.add_argument("--fail-fast", action="store_true")
    batch.set_defaults(handler=_run_batch)

    capabilities = subparsers.add_parser(
        "capabilities", help="Print supported operations and defaults"
    )
    capabilities.set_defaults(handler=_run_capabilities)

    install = subparsers.add_parser(
        "install", help="Configure the Codex skill and MCP for an existing checkout"
    )
    _add_install_arguments(install, include_model=True)
    install.set_defaults(handler=_run_install)

    uninstall = subparsers.add_parser(
        "uninstall", help="Remove only router-imagegen-managed Codex entries"
    )
    _add_install_arguments(uninstall, include_model=False)
    uninstall.set_defaults(handler=_run_uninstall)
    return parser


def _add_install_arguments(
    parser: argparse.ArgumentParser, *, include_model: bool
) -> None:
    if include_model:
        parser.add_argument(
            "--image-model",
            default=DEFAULT_MODEL,
            help="fixed image model or auto routing (default: auto)",
        )


def _add_common_arguments(parser: argparse.ArgumentParser, *, include_prompt: bool = True) -> None:
    if include_prompt:
        prompt_group = parser.add_mutually_exclusive_group(required=True)
        prompt_group.add_argument("--prompt")
        prompt_group.add_argument("--prompt-file")
    parser.add_argument("--model", help="image model or auto routing")
    parser.add_argument(
        "--model-profile",
        choices=["auto", "speed", "precision"],
        default=DEFAULT_MODEL_PROFILE,
        help="local automatic-routing preference (default: auto)",
    )
    parser.add_argument("--n", type=int, default=1)
    parser.add_argument("--size", default=DEFAULT_SIZE)
    parser.add_argument("--quality", default=DEFAULT_QUALITY)
    parser.add_argument("--background", choices=["transparent", "opaque", "auto"])
    parser.add_argument(
        "--output-format",
        default=DEFAULT_OUTPUT_FORMAT,
        choices=["png", "jpeg", "jpg", "webp"],
    )
    parser.add_argument("--output-compression", type=int)
    parser.add_argument("--out", default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--out-dir")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--timeout", type=float)
    parser.add_argument("--max-attempts", type=int)
    parser.add_argument("--downscale-max-dim", type=int)
    parser.add_argument("--downscale-suffix", default="-web")
    prompt_mode = parser.add_mutually_exclusive_group()
    prompt_mode.add_argument(
        "--augment",
        action="store_true",
        help="explicitly structure the prompt using supplied prompt fields",
    )
    prompt_mode.add_argument(
        "--no-augment",
        dest="augment",
        action="store_false",
        help="force prompt pass-through even when structured fields are supplied",
    )
    parser.set_defaults(augment=None)

    parser.add_argument("--use-case")
    parser.add_argument("--asset-type")
    parser.add_argument("--input-images")
    parser.add_argument("--scene")
    parser.add_argument("--subject")
    parser.add_argument("--style")
    parser.add_argument("--composition")
    parser.add_argument("--lighting")
    parser.add_argument("--palette")
    parser.add_argument("--materials")
    parser.add_argument("--text")
    parser.add_argument("--constraints")
    parser.add_argument("--negative")


def _client(args: argparse.Namespace) -> RouterImageClient:
    return RouterImageClient(
        timeout=args.timeout,
        max_attempts=args.max_attempts,
    )


def _read_prompt(args: argparse.Namespace) -> str:
    if getattr(args, "prompt_file", None):
        path = Path(args.prompt_file).expanduser()
        if not path.is_file():
            raise ValueError(f"prompt file does not exist: {path}")
        prompt = path.read_text(encoding="utf-8")
    else:
        prompt = getattr(args, "prompt", "")
    if not prompt or not prompt.strip():
        raise ValueError("prompt must not be empty")
    return prompt.strip()


def _prompt_fields(args: argparse.Namespace) -> dict[str, str]:
    return compact_dict(
        {field: getattr(args, field, None) for field in PROMPT_FIELDS}
    )


def _prepare_prompt(args: argparse.Namespace, prompt: str | None = None) -> str:
    source = _read_prompt(args) if prompt is None else prompt
    fields = _prompt_fields(args)
    enabled = args.augment if args.augment is not None else bool(fields)
    return augment_prompt(source, fields, enabled=enabled)


def _request_args(args: argparse.Namespace, prompt: str) -> dict[str, Any]:
    return compact_dict(
        {
            "prompt": prompt,
            "model": args.model,
            "model_profile": args.model_profile,
            "n": args.n,
            "size": args.size,
            "quality": args.quality,
            "background": args.background,
            "output_format": normalize_output_format(args.output_format),
            "output_compression": args.output_compression,
        }
    )


def _run_generate(args: argparse.Namespace) -> int:
    client = _client(args)
    prompt = _prepare_prompt(args)
    request = _request_args(args, prompt)
    payload = client.build_generate_payload(**request)
    paths = build_output_paths(
        count=args.n,
        output_format=payload["output_format"],
        out=args.out,
        out_dir=args.out_dir,
    )
    _planned_output_paths(paths, args)
    if args.dry_run:
        _print_json(
            {
                "endpoint": client.endpoint("generations"),
                "provider": client.provider_id,
                "credential_source": client.api_key_source,
                "outputs": [str(path) for path in paths],
                **payload,
            }
        )
        return 0

    _preflight_outputs(paths, args)
    started = time.monotonic()
    response = client.generate(**request)
    written = _write_outputs(response, paths, args)
    _print_summary("generate", response.request_id, written, time.monotonic() - started)
    return 0


def _run_edit(args: argparse.Namespace) -> int:
    client = _client(args)
    prompt = _prepare_prompt(args)
    request = {
        **_request_args(args, prompt),
        "images": args.image,
        "mask": args.mask,
        "input_fidelity": args.input_fidelity,
    }
    body, content_type, preview = client.build_edit_request(**request)
    del body
    paths = build_output_paths(
        count=args.n,
        output_format=preview["output_format"],
        out=args.out,
        out_dir=args.out_dir,
    )
    _planned_output_paths(paths, args)
    if args.dry_run:
        _print_json(
            {
                "endpoint": client.endpoint("edits"),
                "provider": client.provider_id,
                "content_type": content_type.split(";", 1)[0],
                "credential_source": client.api_key_source,
                "outputs": [str(path) for path in paths],
                **preview,
            }
        )
        return 0

    _preflight_outputs(paths, args)
    started = time.monotonic()
    response = client.edit(**request)
    written = _write_outputs(response, paths, args)
    _print_summary("edit", response.request_id, written, time.monotonic() - started)
    return 0


def _run_batch(args: argparse.Namespace) -> int:
    if not args.out_dir:
        raise ValueError("generate-batch requires --out-dir")
    if not 1 <= args.concurrency <= 25:
        raise ValueError("concurrency must be between 1 and 25")
    jobs = _read_jobs(args.input)
    client = _client(args)
    base_request = _request_args(args, "placeholder")
    base_request.pop("prompt")
    base_fields = _prompt_fields(args)

    prepared: list[tuple[int, dict[str, Any], list[Path]]] = []
    claimed_paths: set[str] = set()
    for index, job in enumerate(jobs, start=1):
        prompt_fields = {**base_fields}
        nested_fields = job.get("fields")
        if nested_fields is not None and not isinstance(nested_fields, dict):
            raise ValueError(f"job {index} fields must be an object")
        if isinstance(nested_fields, dict):
            prompt_fields.update(compact_dict(nested_fields))
        prompt_fields.update(
            compact_dict({field: job.get(field) for field in PROMPT_FIELDS})
        )
        for field, value in prompt_fields.items():
            if not isinstance(value, str):
                raise ValueError(f"job {index} prompt field {field} must be a string")
        prompt_value = job["prompt"]
        enabled = args.augment if args.augment is not None else bool(prompt_fields)
        prompt = augment_prompt(prompt_value, prompt_fields, enabled=enabled)
        request = {**base_request, "prompt": prompt}
        request.update(compact_dict({field: job.get(field) for field in REQUEST_FIELDS}))
        request["output_format"] = normalize_output_format(request.get("output_format"))
        payload = client.build_generate_payload(**request)
        filename_value = job.get("out")
        if filename_value is not None and (
            not isinstance(filename_value, str) or not filename_value.strip()
        ):
            raise ValueError(f"job {index} out must be a non-empty string")
        filename = filename_value or f"{index:03d}-{slugify(prompt_value)}"
        paths = build_output_paths(
            count=int(payload["n"]),
            output_format=str(payload["output_format"]),
            out_dir=args.out_dir,
            filename=Path(filename).name,
        )
        planned_paths = _planned_output_paths(paths, args)
        claim_keys = {_path_claim_key(path) for path in planned_paths}
        duplicates = claimed_paths.intersection(claim_keys)
        if duplicates:
            raise ValueError(
                f"batch jobs resolve to the same output: {next(iter(duplicates))}"
            )
        claimed_paths.update(claim_keys)
        prepared.append((index, request, paths))

    if args.dry_run:
        for index, request, paths in prepared:
            _print_json(
                {
                    "endpoint": client.endpoint("generations"),
                    "provider": client.provider_id,
                    "job": index,
                    "credential_source": client.api_key_source,
                    "outputs": [str(path) for path in paths],
                    **client.build_generate_payload(**request),
                }
            )
        return 0

    for _index, _request, paths in prepared:
        _preflight_outputs(paths, args)

    failures: list[tuple[int, str]] = []

    def execute(item: tuple[int, dict[str, Any], list[Path]]) -> tuple[int, list[Path]]:
        index, request, paths = item
        response = client.generate(**request)
        return index, _write_outputs(response, paths, args)

    submitted: set[int] = set()
    stop_submitting = False
    iterator = iter(prepared)

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        futures: dict[concurrent.futures.Future[tuple[int, list[Path]]], int] = {}

        def fill_slots() -> None:
            while not stop_submitting and len(futures) < args.concurrency:
                try:
                    item = next(iterator)
                except StopIteration:
                    return
                future = executor.submit(execute, item)
                futures[future] = item[0]
                submitted.add(item[0])

        fill_slots()
        while futures:
            done, _ = concurrent.futures.wait(
                futures,
                return_when=concurrent.futures.FIRST_COMPLETED,
            )
            for future in done:
                index = futures.pop(future)
                try:
                    _, written = future.result()
                    print(
                        f"job={index} status=ok "
                        f"outputs={json.dumps([str(p) for p in written])}"
                    )
                except Exception as exc:  # every started job is reported
                    failures.append((index, str(exc)))
                    print(f"job={index} status=error error={exc}", file=sys.stderr)
                    if args.fail_fast:
                        stop_submitting = True
            fill_slots()
    if failures:
        skipped = [index for index, _request, _paths in prepared if index not in submitted]
        _print_json(
            compact_dict(
                {
                    "failed_jobs": failures,
                    "skipped_jobs": skipped or None,
                }
            )
        )
        return 1
    return 0


def _run_capabilities(_args: argparse.Namespace) -> int:
    client = RouterImageClient()
    configured_model = os.getenv("ROUTER_IMAGE_MODEL", DEFAULT_MODEL)
    _print_json(
        {
            "operations": ["generate", "edit", "generate-batch"],
            "provider": client.provider_id,
            "base_url": client.base_url,
            "credential_configured": bool(client.api_key),
            "credential_source": client.api_key_source,
            "default_model": configured_model,
            "effective_models": {
                "generate": resolve_image_model(
                    "generate",
                    configured_model=configured_model,
                    model_profile=DEFAULT_MODEL_PROFILE,
                ),
                "edit": resolve_image_model(
                    "edit",
                    configured_model=configured_model,
                    model_profile=DEFAULT_MODEL_PROFILE,
                ),
            },
            "model_profiles": {
                "auto": {
                    "generate": DEFAULT_GENERATE_MODEL,
                    "edit": DEFAULT_EDIT_MODEL,
                },
                "speed": DEFAULT_GENERATE_MODEL,
                "precision": DEFAULT_EDIT_MODEL,
            },
            "default_size": DEFAULT_SIZE,
            "default_quality": DEFAULT_QUALITY,
            "effective_qualities": {
                "generate": DEFAULT_QUALITY,
                "edit": DEFAULT_EDIT_QUALITY,
            },
            "qualities": ["low", "medium", "high", "xhigh", "max", "auto"],
            "formats": ["png", "jpeg", "webp"],
            "max_input_images": 16,
            "max_images_per_request": 10,
            "mask": True,
            "inline_mcp_images": True,
        }
    )
    return 0


def _print_integration_plan(operation: str, plan: Any) -> None:
    print(f"{operation}:")
    provider = getattr(plan, "provider", None)
    if provider is not None:
        print(f"  provider: {provider.provider_id}")
        print(f"  config: {provider.config_path}")
    else:
        print(f"  config: {getattr(plan, 'config_path', '')}")
    for change in getattr(plan, "changes", ()):
        detail = f" ({change.detail})" if change.detail else ""
        print(f"  {change.action}: {change.path}{detail}")
    for warning in getattr(plan, "warnings", ()):
        print(f"  warning: {warning}")
    if not getattr(plan, "changed", False):
        print("  no managed changes required")


def _run_install(args: argparse.Namespace) -> int:
    plan = plan_install(
        image_model=args.image_model,
        python_command=sys.executable,
    )
    _print_integration_plan("install", plan)
    install_integration(plan)
    print("install complete; restart Codex to reload the skill and MCP")
    return 0


def _run_uninstall(args: argparse.Namespace) -> int:
    plan = plan_uninstall()
    _print_integration_plan("uninstall", plan)
    uninstall_integration(plan)
    print("uninstall complete; the checkout and virtual environment were kept")
    return 0


def _write_outputs(
    response: Any,
    paths: list[Path],
    args: argparse.Namespace,
) -> list[Path]:
    paths = [
        path.with_suffix(f".{image.extension}")
        for image, path in zip(
            response.images,
            paths[: len(response.images)],
            strict=True,
        )
    ]
    conflict = "overwrite" if args.force else "error"
    written = save_response(response, paths, conflict=conflict)
    if args.downscale_max_dim is not None:
        written.extend(
            write_downscaled_copies(
                response,
                written,
                max_dimension=args.downscale_max_dim,
                suffix=args.downscale_suffix,
                conflict=conflict,
            )
        )
    return written


def _preflight_outputs(paths: list[Path], args: argparse.Namespace) -> None:
    candidates = _planned_output_paths(paths, args)
    prepare_output_paths(
        candidates,
        conflict="overwrite" if args.force else "error",
    )


def _planned_output_paths(
    paths: list[Path],
    args: argparse.Namespace,
) -> list[Path]:
    candidates = list(paths)
    if args.downscale_max_dim is not None:
        suffix = args.downscale_suffix
        if not suffix:
            raise ValueError("downscale_suffix must not be empty when downscaling")
        if suffix and not suffix.startswith(("-", "_")):
            suffix = f"-{suffix}"
        candidates.extend(
            path.with_name(f"{path.stem}{suffix}{path.suffix}") for path in paths
        )
    return candidates


def _path_claim_key(path: Path) -> str:
    normalized = unicodedata.normalize("NFC", str(path.resolve()))
    if os.name == "nt" or sys.platform == "darwin":
        normalized = normalized.casefold()
    return normalized


def _read_jobs(value: str) -> list[dict[str, Any]]:
    path = Path(value).expanduser()
    if not path.is_file():
        raise ValueError(f"batch input does not exist: {path}")
    jobs: list[dict[str, Any]] = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            value: Any = json.loads(line) if line.startswith("{") else line
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON on line {line_number}: {exc}") from exc
        if isinstance(value, str):
            value = {"prompt": value}
        if (
            not isinstance(value, dict)
            or not isinstance(value.get("prompt"), str)
            or not value["prompt"].strip()
        ):
            raise ValueError(f"job on line {line_number} must contain a prompt")
        jobs.append(value)
    if not jobs:
        raise ValueError("batch input contains no jobs")
    if len(jobs) > MAX_BATCH_JOBS:
        raise ValueError(f"batch input exceeds the {MAX_BATCH_JOBS}-job limit")
    return jobs


def _print_summary(
    operation: str,
    request_id: str | None,
    written: list[Path],
    elapsed: float,
) -> None:
    _print_json(
        {
            "operation": operation,
            "status": "ok",
            "request_id": request_id,
            "elapsed_seconds": round(elapsed, 2),
            "outputs": [str(path) for path in written],
        }
    )


def _print_json(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if getattr(args, "downscale_max_dim", None) is not None and args.downscale_max_dim < 1:
            raise ValueError("downscale_max_dim must be at least one")
        return int(args.handler(args))
    except (ValueError, ImageGenerationError, FileExistsError, OSError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
