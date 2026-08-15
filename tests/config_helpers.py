from __future__ import annotations

import json
from pathlib import Path


def write_codex_config(
    codex_home: str | Path,
    *,
    base_url: str = "https://images.example/v1",
    token: str = "test-key",
    provider_id: str = "primary_router",
) -> Path:
    home = Path(codex_home)
    home.mkdir(parents=True, exist_ok=True)
    path = home / "config.toml"
    path.write_text(
        "\n".join(
            [
                f"model_provider = {json.dumps(provider_id)}",
                "",
                f"[model_providers.{provider_id}]",
                'name = "Test Provider"',
                f"base_url = {json.dumps(base_url)}",
                'wire_api = "responses"',
                "requires_openai_auth = true",
                f"experimental_bearer_token = {json.dumps(token)}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path
