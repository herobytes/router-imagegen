from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from router_imagegen.client import RouterImageClient
from router_imagegen.codex_config import (
    CodexProviderConfigError,
    codex_config_path,
    load_codex_provider_config,
)
from tests.config_helpers import write_codex_config


class CodexProviderConfigTests(unittest.TestCase):
    def test_loads_selected_provider_inline_bearer_without_exposing_it(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = write_codex_config(temporary, token="super-secret-token")
            provider = load_codex_provider_config(path, environment={})

        self.assertEqual(provider.provider_id, "primary_router")
        self.assertEqual(provider.base_url, "https://images.example/v1")
        self.assertEqual(provider.bearer_token, "super-secret-token")
        self.assertEqual(
            provider.credential_source,
            "codex_config:model_providers.primary_router.experimental_bearer_token",
        )
        self.assertNotIn("super-secret-token", repr(provider))

    def test_uses_only_the_provider_selected_by_model_provider(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.toml"
            path.write_text(
                '''model_provider = "second_router"

[model_providers.first_router]
base_url = "https://first.example/v1"
experimental_bearer_token = "first-secret"

[model_providers.second_router]
base_url = "https://second.example/openai/v1"
experimental_bearer_token = "second-secret"
''',
                encoding="utf-8",
            )
            provider = load_codex_provider_config(path)

        self.assertEqual(provider.provider_id, "second_router")
        self.assertEqual(provider.base_url, "https://second.example/openai/v1")
        self.assertEqual(provider.bearer_token, "second-secret")
        self.assertNotIn("first-secret", repr(provider))
        self.assertNotIn("second-secret", repr(provider))

    def test_rejects_provider_env_key_even_when_inline_bearer_exists(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.toml"
            path.write_text(
                """model_provider = "primary_router"

[model_providers.primary_router]
base_url = "https://images.example/v1"
env_key = "ROUTER_KEY"
experimental_bearer_token = "inline-token-must-not-win"
""",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                CodexProviderConfigError,
                "does not read credential environment variables",
            ) as raised:
                load_codex_provider_config(
                    path,
                    environment={"ROUTER_KEY": "must-not-be-used"},
                )

        self.assertNotIn("must-not-be-used", str(raised.exception))

    def test_requires_explicit_provider_credential_before_network(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.toml"
            path.write_text(
                """model_provider = "primary_router"

[model_providers.primary_router]
base_url = "https://images.example/v1"
requires_openai_auth = true
""",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                CodexProviderConfigError, "Codex-managed login auth"
            ):
                RouterImageClient(codex_config=path)

    def test_missing_selected_provider_and_malformed_toml_are_secret_safe(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.toml"
            path.write_text('model_provider = "missing"\n', encoding="utf-8")
            with self.assertRaisesRegex(
                CodexProviderConfigError, "no custom provider definition"
            ):
                load_codex_provider_config(path)

            path.write_text(
                'experimental_bearer_token = "never-print-this"\ninvalid = ]\n',
                encoding="utf-8",
            )
            with self.assertRaises(CodexProviderConfigError) as raised:
                load_codex_provider_config(path)
            self.assertNotIn("never-print-this", str(raised.exception))

    def test_requires_an_explicit_exact_model_provider(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.toml"
            path.write_text(
                '''[model_providers.openai]
base_url = "https://must-not-be-selected.example/v1"
experimental_bearer_token = "must-not-be-used"
''',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                CodexProviderConfigError, "must define model_provider"
            ) as missing:
                load_codex_provider_config(path)

            path.write_text(
                '''model_provider = " primary_router "

[model_providers.primary_router]
base_url = "https://images.example/v1"
experimental_bearer_token = "must-not-be-used"
''',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                CodexProviderConfigError, "surrounding whitespace"
            ) as whitespace:
                load_codex_provider_config(path)

        self.assertNotIn("must-not-be-used", str(missing.exception))
        self.assertNotIn("must-not-be-used", str(whitespace.exception))

    def test_rejects_header_unsafe_bearer_without_exposing_it(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = write_codex_config(
                temporary,
                token="secret-prefix\r\nX-Injected: secret-suffix",
            )
            with self.assertRaisesRegex(
                CodexProviderConfigError, "visible ASCII characters"
            ) as raised:
                load_codex_provider_config(path)

        self.assertNotIn("secret-prefix", str(raised.exception))
        self.assertNotIn("secret-suffix", str(raised.exception))

    def test_client_defaults_to_codex_home_provider(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            write_codex_config(temporary, token="configured-token")
            client = RouterImageClient(codex_config=codex_config_path(
                environment={"CODEX_HOME": temporary}
            ))

        self.assertEqual(client.provider_id, "primary_router")
        self.assertEqual(client.api_key, "configured-token")
        self.assertEqual(client.base_url, "https://images.example/v1")

if __name__ == "__main__":
    unittest.main()
