"""Load the active custom model provider from Codex user configuration."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 compatibility
    import tomli as tomllib  # type: ignore[no-redef]


class CodexProviderConfigError(RuntimeError):
    """Raised when the base user config cannot supply image API routing."""


@dataclass(frozen=True, repr=False)
class CodexProviderConfig:
    """Provider fields needed by the standalone image client."""

    provider_id: str
    base_url: str
    bearer_token: str = field(repr=False)
    credential_source: str
    config_path: Path


def codex_config_path(
    *,
    environment: Mapping[str, str] | None = None,
) -> Path:
    """Return `${CODEX_HOME:-$HOME/.codex}/config.toml`."""

    environ = os.environ if environment is None else environment
    configured_home = environ.get("CODEX_HOME", "").strip()
    codex_home = (
        Path(configured_home).expanduser()
        if configured_home
        else Path.home() / ".codex"
    )
    return codex_home / "config.toml"


def load_codex_provider_config(
    config_path: str | Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> CodexProviderConfig:
    """Load the custom provider selected in the base Codex user config."""

    environ = os.environ if environment is None else environment
    path = (
        Path(config_path).expanduser()
        if config_path is not None
        else codex_config_path(environment=environ)
    )
    if not path.is_file():
        raise CodexProviderConfigError(f"Codex config file was not found: {path}")

    try:
        with path.open("rb") as handle:
            config = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError):
        raise CodexProviderConfigError(
            f"Codex config file could not be read as TOML: {path}"
        ) from None

    provider_id = config.get("model_provider")
    if not isinstance(provider_id, str) or not provider_id:
        raise CodexProviderConfigError(
            "Codex config must define model_provider as a non-empty string"
        )
    if provider_id != provider_id.strip():
        raise CodexProviderConfigError(
            "Codex config model_provider must not contain surrounding whitespace"
        )

    providers = config.get("model_providers")
    if not isinstance(providers, dict):
        raise CodexProviderConfigError(
            f"Codex model_provider {provider_id!r} has no custom provider definition"
        )
    provider = providers.get(provider_id)
    if not isinstance(provider, dict):
        raise CodexProviderConfigError(
            f"Codex model_provider {provider_id!r} is not defined under model_providers"
        )

    base_url = provider.get("base_url")
    if not isinstance(base_url, str) or not base_url.strip():
        raise CodexProviderConfigError(
            f"Codex provider {provider_id!r} must define a non-empty base_url"
        )

    token, source = _resolve_bearer_token(provider_id, provider)
    return CodexProviderConfig(
        provider_id=provider_id,
        base_url=base_url.strip(),
        bearer_token=token,
        credential_source=source,
        config_path=path,
    )


def _resolve_bearer_token(
    provider_id: str,
    provider: dict[str, object],
) -> tuple[str, str]:
    prefix = f"codex_config:model_providers.{provider_id}"

    if "env_key" in provider:
        raise CodexProviderConfigError(
            f"Codex provider {provider_id!r} defines env_key, but this image MCP "
            "does not read credential environment variables; remove env_key and "
            "configure experimental_bearer_token in the same provider table"
        )

    if "experimental_bearer_token" in provider:
        token = provider["experimental_bearer_token"]
        if not isinstance(token, str) or not token:
            raise CodexProviderConfigError(
                f"Codex provider {provider_id!r} experimental_bearer_token must "
                "be a non-empty string"
            )
        if not token.isascii() or any(not 0x21 <= ord(char) <= 0x7E for char in token):
            raise CodexProviderConfigError(
                f"Codex provider {provider_id!r} experimental_bearer_token must "
                "contain only visible ASCII characters without whitespace"
            )
        return token, f"{prefix}.experimental_bearer_token"

    if "auth" in provider:
        raise CodexProviderConfigError(
            f"Codex provider {provider_id!r} uses command-backed auth, which this "
            "local image MCP does not execute; configure experimental_bearer_token "
            "in the same provider table"
        )
    if provider.get("requires_openai_auth") is True:
        raise CodexProviderConfigError(
            f"Codex provider {provider_id!r} relies only on Codex-managed login auth, "
            "which is not exposed to this local image MCP; configure "
            "experimental_bearer_token in the same provider table"
        )
    raise CodexProviderConfigError(
        f"Codex provider {provider_id!r} does not define "
        "experimental_bearer_token"
    )
