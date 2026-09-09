from __future__ import annotations

import contextlib
import errno
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from router_imagegen.cli import main
from router_imagegen.client import (
    RouterImageClient,
    ImageData,
    ImageGenerationError,
    ImageResponse,
)
from tests.http_stub import PNG_BYTES
from tests.config_helpers import write_codex_config


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.codex_home = tempfile.TemporaryDirectory()
        write_codex_config(self.codex_home.name, token="cli-test-secret")
        self.environment = mock.patch.dict(
            os.environ,
            {"CODEX_HOME": self.codex_home.name, "ROUTER_IMAGE_MODEL": "auto"},
        )
        self.environment.start()

    def tearDown(self) -> None:
        self.environment.stop()
        self.codex_home.cleanup()

    def invoke(self, argv: list[str]) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_capabilities(self) -> None:
        code, stdout, stderr = self.invoke(["capabilities"])
        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertIn("edit", payload["operations"])
        self.assertTrue(payload["inline_mcp_images"])
        self.assertEqual(payload["provider"], "primary_router")
        self.assertEqual(payload["default_model"], "auto")
        self.assertEqual(
            payload["effective_models"],
            {
                "generate": "gpt-image-2.5-flare",
                "edit": "gpt-image-2.5-sunburst",
            },
        )
        self.assertEqual(
            payload["effective_qualities"], {"generate": "medium", "edit": "high"}
        )
        self.assertNotIn("cli-test-secret", stdout)

    def test_generate_dry_run_uses_codex_provider_without_request(self) -> None:
        code, stdout, stderr = self.invoke(
            [
                "generate",
                "--prompt",
                "a cat",
                "--size",
                "1024x1024",
                "--out",
                "cat.png",
                "--dry-run",
            ]
        )
        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertTrue(payload["endpoint"].endswith("/v1/images/generations"))
        self.assertEqual(payload["provider"], "primary_router")
        self.assertEqual(payload["model"], "gpt-image-2.5-flare")
        self.assertEqual(payload["prompt"], "a cat")
        self.assertNotIn("moderation", payload)
        self.assertNotIn("cli-test-secret", stdout)

    def test_generate_rejects_removed_moderation_option(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            self.invoke(
                [
                    "generate",
                    "--prompt",
                    "a cat",
                    "--moderation",
                    "low",
                    "--dry-run",
                ]
            )
        self.assertEqual(raised.exception.code, 2)

    def test_generate_routes_precision_profile_without_changing_prompt(self) -> None:
        code, stdout, stderr = self.invoke(
            [
                "generate",
                "--prompt",
                "精细课程海报",
                "--model-profile",
                "precision",
                "--quality",
                "xhigh",
                "--dry-run",
            ]
        )
        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(payload["model"], "gpt-image-2.5-sunburst")
        self.assertEqual(payload["quality"], "xhigh")
        self.assertEqual(payload["prompt"], "精细课程海报")
        self.assertNotIn("model_profile", payload)

    def test_edit_dry_run_lists_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / "input.png"
            image.write_bytes(PNG_BYTES)
            code, stdout, stderr = self.invoke(
                [
                    "edit",
                    "--prompt",
                    "change only the background",
                    "--image",
                    str(image),
                    "--size",
                    "1024x1024",
                    "--dry-run",
                ]
            )
        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(payload["images"], [str(image)])
        self.assertEqual(payload["model"], "gpt-image-2.5-sunburst")
        self.assertEqual(payload["quality"], "high")
        self.assertEqual(payload["prompt"], "change only the background")

    def test_prompt_augmentation_requires_opt_in_or_explicit_fields(self) -> None:
        cases = (
            (["--augment"], "Primary request: a cat"),
            (["--style", "watercolor"], "Primary request: a cat\nStyle/medium: watercolor"),
            (["--no-augment", "--style", "watercolor"], "a cat"),
        )
        for arguments, expected in cases:
            with self.subTest(arguments=arguments):
                code, stdout, stderr = self.invoke(
                    ["generate", "--prompt", "a cat", *arguments, "--dry-run"]
                )
                self.assertEqual(code, 0, stderr)
                self.assertEqual(json.loads(stdout)["prompt"], expected)

    def test_batch_dry_run_supports_string_and_object_jobs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            jobs = Path(temporary) / "jobs.jsonl"
            jobs.write_text(
                "a cat\n"
                '{"prompt":"a dog","out":"dog.png","size":"1024x1024",'
                '"moderation":"low","model_profile":"precision"}\n',
                encoding="utf-8",
            )
            out_dir = Path(temporary) / "out"
            code, stdout, stderr = self.invoke(
                [
                    "generate-batch",
                    "--input",
                    str(jobs),
                    "--out-dir",
                    str(out_dir),
                    "--size",
                    "1024x1024",
                    "--dry-run",
                ]
            )
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stdout.count('"job"'), 2)
        self.assertIn("dog.png", stdout)
        self.assertIn('"prompt": "a cat"', stdout)
        self.assertIn('"prompt": "a dog"', stdout)
        self.assertNotIn("Primary request", stdout)
        self.assertIn("gpt-image-2.5-flare", stdout)
        self.assertIn("gpt-image-2.5-sunburst", stdout)
        self.assertNotIn("moderation", stdout)
        self.assertNotIn("model_profile", stdout)

    def test_invalid_size_returns_error(self) -> None:
        code, _stdout, stderr = self.invoke(
            ["generate", "--prompt", "a cat", "--size", "1025x1024", "--dry-run"]
        )
        self.assertEqual(code, 1)
        self.assertIn("multiples of 16", stderr)

    def test_batch_rejects_null_prompt_and_non_string_format(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            for content, expected in (
                ('{"prompt":null}\n', "must contain a prompt"),
                ('{"prompt":"cat","output_format":7}\n', "output_format must be a string"),
                ('{"prompt":"cat","background":[]}\n', "background must be a string"),
                ('{"prompt":"cat","model_profile":[]}\n', "model_profile"),
            ):
                with self.subTest(content=content):
                    jobs = Path(temporary) / "jobs.jsonl"
                    jobs.write_text(content, encoding="utf-8")
                    code, _stdout, stderr = self.invoke(
                        [
                            "generate-batch",
                            "--input",
                            str(jobs),
                            "--out-dir",
                            str(Path(temporary) / "out"),
                            "--dry-run",
                        ]
                    )
                    self.assertEqual(code, 1)
                    self.assertIn(expected, stderr)

    def test_batch_fail_fast_reports_started_jobs_and_skips_new_jobs(self) -> None:
        config_path = Path(self.codex_home.name) / "config.toml"

        class FakeClient:
            def __init__(self) -> None:
                self.validator = RouterImageClient(codex_config=config_path)
                self.api_key_source = self.validator.api_key_source

            def endpoint(self, operation: str) -> str:
                return self.validator.endpoint(operation)

            def build_generate_payload(self, **request: object) -> dict[str, object]:
                return self.validator.build_generate_payload(**request)  # type: ignore[arg-type]

            def generate(self, **request: object) -> ImageResponse:
                prompt = str(request["prompt"])
                if "fail first" in prompt:
                    raise ImageGenerationError("planned failure")
                time.sleep(0.05)
                return ImageResponse(
                    images=[
                        ImageData(
                            data=PNG_BYTES,
                            mime_type="image/png",
                            extension="png",
                        )
                    ],
                    model="gpt-image-2",
                )

        with tempfile.TemporaryDirectory() as temporary:
            jobs = Path(temporary) / "jobs.jsonl"
            jobs.write_text("fail first\nok in flight\nmust be skipped\n", encoding="utf-8")
            with mock.patch("router_imagegen.cli._client", return_value=FakeClient()):
                code, stdout, stderr = self.invoke(
                    [
                        "generate-batch",
                        "--input",
                        str(jobs),
                        "--out-dir",
                        str(Path(temporary) / "out"),
                        "--size",
                        "1024x1024",
                        "--concurrency",
                        "2",
                        "--fail-fast",
                    ]
                )
        self.assertEqual(code, 1)
        self.assertIn("job=1 status=error", stderr)
        self.assertIn("job=2 status=ok", stdout)
        self.assertIn('"skipped_jobs"', stdout)
        self.assertIn("3", stdout)

    def test_existing_output_fails_before_provider_call(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "cat.png"
            output.write_bytes(PNG_BYTES)
            with mock.patch.object(RouterImageClient, "generate") as generate:
                code, _stdout, stderr = self.invoke(
                    [
                        "generate",
                        "--prompt",
                        "a cat",
                        "--size",
                        "1024x1024",
                        "--out",
                        str(output),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("output already exists", stderr)
            generate.assert_not_called()

    def test_invalid_output_parent_fails_before_provider_call(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary) / "not-a-directory"
            parent.write_text("occupied", encoding="utf-8")
            with mock.patch.object(RouterImageClient, "generate") as generate:
                code, _stdout, stderr = self.invoke(
                    [
                        "generate",
                        "--prompt",
                        "a cat",
                        "--out",
                        str(parent / "cat.png"),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("output parent is not a directory", stderr)
            generate.assert_not_called()

    def test_dangling_output_symlink_fails_before_provider_call(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "cat.png"
            try:
                output.symlink_to(Path(temporary) / "missing.png")
            except OSError as exc:
                self.skipTest(f"symbolic links are unavailable: {exc}")
            with mock.patch.object(RouterImageClient, "generate") as generate:
                code, _stdout, stderr = self.invoke(
                    [
                        "generate",
                        "--prompt",
                        "a cat",
                        "--out",
                        str(output),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("output already exists", stderr)
            generate.assert_not_called()

    def test_unsupported_atomic_publish_fails_before_provider_call(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with (
                mock.patch(
                    "router_imagegen.outputs.os.link",
                    side_effect=OSError(errno.ENOTSUP, "hard links unsupported"),
                ),
                mock.patch.object(RouterImageClient, "generate") as generate,
            ):
                code, _stdout, stderr = self.invoke(
                    [
                        "generate",
                        "--prompt",
                        "a cat",
                        "--out",
                        str(Path(temporary) / "cat.png"),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("does not support atomic publishing", stderr)
            generate.assert_not_called()

    def test_unwritable_output_parent_fails_before_provider_call(self) -> None:
        original_open = Path.open

        def deny_probe(path: Path, *args: object, **kwargs: object) -> object:
            if path.name.startswith(".router-imagegen-probe-"):
                raise PermissionError(errno.EACCES, "permission denied")
            return original_open(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as temporary:
            with (
                mock.patch.object(Path, "open", deny_probe),
                mock.patch.object(RouterImageClient, "generate") as generate,
            ):
                code, _stdout, stderr = self.invoke(
                    [
                        "generate",
                        "--prompt",
                        "a cat",
                        "--out",
                        str(Path(temporary) / "cat.png"),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("output parent is not writable", stderr)
            generate.assert_not_called()

    def test_force_rejects_directory_target_before_provider_call(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output_dir = Path(temporary) / "out"
            (output_dir / "image_1.png").mkdir(parents=True)
            with mock.patch.object(RouterImageClient, "generate") as generate:
                code, _stdout, stderr = self.invoke(
                    [
                        "generate",
                        "--prompt",
                        "a cat",
                        "--out-dir",
                        str(output_dir),
                        "--force",
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("non-regular output", stderr)
            generate.assert_not_called()

    def test_batch_downscale_collision_fails_before_provider_call(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            jobs = Path(temporary) / "jobs.jsonl"
            jobs.write_text(
                '{"prompt":"cat","out":"cat"}\n'
                '{"prompt":"dog","out":"cat-web"}\n',
                encoding="utf-8",
            )
            with mock.patch.object(RouterImageClient, "generate") as generate:
                code, _stdout, stderr = self.invoke(
                    [
                        "generate-batch",
                        "--input",
                        str(jobs),
                        "--out-dir",
                        str(Path(temporary) / "out"),
                        "--downscale-max-dim",
                        "512",
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("same output", stderr)
            generate.assert_not_called()

    def test_batch_case_collision_fails_before_provider_call_on_macos(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            jobs = Path(temporary) / "jobs.jsonl"
            jobs.write_text(
                '{"prompt":"cat","out":"Cat"}\n'
                '{"prompt":"dog","out":"cat"}\n',
                encoding="utf-8",
            )
            with (
                mock.patch("router_imagegen.cli.sys.platform", "darwin"),
                mock.patch.object(RouterImageClient, "generate") as generate,
            ):
                code, _stdout, stderr = self.invoke(
                    [
                        "generate-batch",
                        "--input",
                        str(jobs),
                        "--out-dir",
                        str(Path(temporary) / "out"),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("same output", stderr)
            generate.assert_not_called()

    def test_empty_downscale_suffix_fails_before_provider_call(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with mock.patch.object(RouterImageClient, "generate") as generate:
                code, _stdout, stderr = self.invoke(
                    [
                        "generate",
                        "--prompt",
                        "a cat",
                        "--out",
                        str(Path(temporary) / "cat.png"),
                        "--downscale-max-dim",
                        "512",
                        "--downscale-suffix",
                        "",
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("must not be empty", stderr)
            generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
