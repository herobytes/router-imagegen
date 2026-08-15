from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from finerouter_imagegen.client import FineRouterClient
from finerouter_imagegen.codex_config import (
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

        self.assertEqual(provider.provider_id, "finerouter")
        self.assertEqual(provider.base_url, "https://api.finerouter.com/v1")
        self.assertEqual(provider.bearer_token, "super-secret-token")
        self.assertEqual(
            provider.credential_source,
            "codex_config:model_providers.finerouter.experimental_bearer_token",
        )
        self.assertNotIn("super-secret-token", repr(provider))

    def test_rejects_provider_env_key_even_when_inline_bearer_exists(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "config.toml"
            path.write_text(
                """model_provider = "finerouter"

[model_providers.finerouter]
base_url = "https://api.finerouter.com/v1"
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
                """model_provider = "finerouter"

[model_providers.finerouter]
base_url = "https://api.finerouter.com/v1"
requires_openai_auth = true
""",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                CodexProviderConfigError, "Codex-managed login auth"
            ):
                FineRouterClient(codex_config=path)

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

    def test_client_defaults_to_codex_home_provider(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            write_codex_config(temporary, token="configured-token")
            client = FineRouterClient(codex_config=codex_config_path(
                environment={"CODEX_HOME": temporary}
            ))

        self.assertEqual(client.provider_id, "finerouter")
        self.assertEqual(client.api_key, "configured-token")
        self.assertEqual(client.base_url, "https://api.finerouter.com/v1")

if __name__ == "__main__":
    unittest.main()
