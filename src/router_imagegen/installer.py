"""Install and remove the router-imagegen Codex integration.

This module intentionally uses only the Python standard library.  It edits a
marked section of the user's TOML file instead of serializing the whole file,
so unrelated settings, comments, and formatting remain untouched.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    tomllib = None  # type: ignore[assignment]
try:  # tomli is already a project dependency for Python 3.10
    import tomli
except ModuleNotFoundError:  # pragma: no cover - only bare Python 3.10
    tomli = None  # type: ignore[assignment]


DEFAULT_MODEL = "gpt-image-2"
MCP_SERVER_ID = "router_image"
SKILL_NAME = "router-imagegen"

# These comments are an on-disk compatibility contract.  Future releases must
# continue to recognize blocks emitted by earlier releases.
START_MARKER = "# >>> router-imagegen managed block >>>"
END_MARKER = "# <<< router-imagegen managed block <<<"

class InstallerError(RuntimeError):
    """Raised when an install operation is invalid or unsafe."""


class InstallerConfirmationRequired(InstallerError):
    """Raised when a mutating operation was not explicitly confirmed."""


@dataclass(frozen=True)
class ProviderInfo:
    """Non-secret information about the selected Codex provider."""

    provider_id: str
    base_url: str
    config_path: Path
    credential_configured: bool = True


@dataclass(frozen=True)
class InstallOptions:
    """Resolved values used to render and apply an installation."""

    project_root: Path
    config_path: Path
    skill_root: Path
    image_model: str = DEFAULT_MODEL
    builtin_skill_path: Path | None = None
    python_command: Path | None = None


@dataclass(frozen=True)
class FileChange:
    """One planned filesystem change."""

    path: Path
    action: str
    detail: str = ""


@dataclass(frozen=True)
class InstallPlan:
    """A complete, side-effect-free installation plan."""

    options: InstallOptions
    provider: ProviderInfo
    config_before: str = field(repr=False)
    config_after: str = field(repr=False)
    skill_link: Path
    skill_target: Path
    config_changed: bool
    link_action: str
    changes: tuple[FileChange, ...] = field(default_factory=tuple)
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def changed(self) -> bool:
        return self.config_changed or self.link_action == "create"


@dataclass(frozen=True)
class UninstallPlan:
    """A complete, side-effect-free removal plan."""

    config_path: Path
    skill_link: Path
    skill_target: Path | None
    config_before: str = field(repr=False)
    config_after: str = field(repr=False)
    config_changed: bool
    link_action: str
    changes: tuple[FileChange, ...] = field(default_factory=tuple)
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def changed(self) -> bool:
        return self.config_changed or self.link_action == "remove"


@dataclass(frozen=True)
class OperationResult:
    """Result returned after applying or previewing a plan."""

    operation: str
    changed: bool
    dry_run: bool
    plan: InstallPlan | UninstallPlan


def resolve_codex_home(
    *,
    environment: Mapping[str, str] | None = None,
    home: str | Path | None = None,
) -> Path:
    """Resolve CODEX_HOME, falling back to the user's .codex directory."""

    environ = os.environ if environment is None else environment
    configured = str(environ.get("CODEX_HOME", "")).strip()
    if configured:
        return Path(configured).expanduser().resolve(strict=False)
    base = Path(home).expanduser() if home is not None else Path.home()
    return (base / ".codex").resolve(strict=False)


def resolve_config_path(
    config_path: str | Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
    home: str | Path | None = None,
) -> Path:
    """Resolve an explicit config path or CODEX_HOME/config.toml."""

    if config_path is not None:
        return Path(config_path).expanduser().resolve(strict=False)
    return resolve_codex_home(environment=environment, home=home) / "config.toml"


def default_skill_root(*, home: str | Path | None = None) -> Path:
    """Return the per-user skill root used by Codex Desktop."""

    base = Path(home).expanduser() if home is not None else Path.home()
    return (base / ".agents" / "skills").resolve(strict=False)


def resolve_project_root(project_root: str | Path | None = None) -> Path:
    """Resolve a checkout root, defaulting to this package's checkout."""

    if project_root is not None:
        return Path(project_root).expanduser().resolve(strict=False)
    candidate = Path(__file__).resolve().parents[2]
    if (candidate / "SKILL.md").is_file():
        return candidate
    return Path.cwd().resolve()


def discover_builtin_skill_path(
    *,
    codex_home: str | Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> Path:
    """Find the bundled imagegen skill, returning its conventional path if absent."""

    environ = os.environ if environment is None else environment
    explicit = str(environ.get("ROUTER_IMAGEGEN_BUILTIN_SKILL", "")).strip()
    if explicit:
        return Path(explicit).expanduser().resolve(strict=False)
    home_path = (
        Path(codex_home).expanduser().resolve(strict=False)
        if codex_home is not None
        else resolve_codex_home(environment=environ)
    )
    candidates = [
        home_path / "skills" / ".system" / "imagegen",
        Path.home() / ".codex" / "skills" / ".system" / "imagegen",
    ]
    for candidate in candidates:
        if (candidate / "SKILL.md").is_file():
            return candidate.resolve(strict=False)
    return candidates[0].resolve(strict=False)


def validate_selected_provider(
    config_path: str | Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> ProviderInfo:
    """Validate the selected provider without returning or printing its token."""

    path = resolve_config_path(config_path, environment=environment)
    if not path.is_file():
        raise InstallerError(f"Codex config file was not found: {path}")
    text = _read_text(path)
    config = _parse_toml(text, path)
    provider_id = config.get("model_provider")
    if not isinstance(provider_id, str) or not provider_id:
        raise InstallerError("Codex config must define a non-empty model_provider")
    if provider_id != provider_id.strip():
        raise InstallerError(
            "Codex config model_provider must not contain surrounding whitespace"
        )
    providers = config.get("model_providers")
    if not isinstance(providers, dict):
        raise InstallerError(
            f"Selected provider {provider_id!r} is not defined under model_providers"
        )
    provider = providers.get(provider_id)
    if not isinstance(provider, dict):
        raise InstallerError(
            f"Selected provider {provider_id!r} is not defined under model_providers"
        )
    base_url = provider.get("base_url")
    if not isinstance(base_url, str) or not base_url.strip():
        raise InstallerError(
            f"Provider {provider_id!r} must define a non-empty base_url"
        )
    normalized_url = base_url.strip().rstrip("/")
    if any(ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F for char in normalized_url):
        raise InstallerError(f"Provider {provider_id!r} base_url contains control characters")
    try:
        parsed = urlsplit(normalized_url)
        hostname = parsed.hostname
        parsed.port
    except ValueError:
        raise InstallerError(
            f"Provider {provider_id!r} base_url is malformed"
        ) from None
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise InstallerError(
            f"Provider {provider_id!r} base_url must be an absolute http(s) URL"
        )
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise InstallerError(
            f"Provider {provider_id!r} base_url must not contain credentials, "
            "a query, or a fragment"
        )
    if not hostname:
        raise InstallerError(f"Provider {provider_id!r} base_url must include a hostname")
    if parsed.scheme == "http" and not _is_loopback_host(hostname):
        raise InstallerError(
            f"Provider {provider_id!r} base_url must use HTTPS "
            "except for loopback testing"
        )
    if "env_key" in provider:
        raise InstallerError(
            f"Provider {provider_id!r} defines env_key, but router-imagegen "
            "requires experimental_bearer_token in the same provider table"
        )
    if "experimental_bearer_token" not in provider:
        raise InstallerError(
            f"Provider {provider_id!r} must define experimental_bearer_token; "
            "the installer does not read env_key or login credentials"
        )
    token = provider.get("experimental_bearer_token")
    if (
        not isinstance(token, str)
        or not token
        or not token.isascii()
        or any(not 0x21 <= ord(char) <= 0x7E for char in token)
    ):
        raise InstallerError(
            f"Provider {provider_id!r} experimental_bearer_token is invalid"
        )
    return ProviderInfo(
        provider_id=provider_id,
        base_url=normalized_url,
        config_path=path,
        credential_configured=True,
    )


def build_install_options(
    *,
    project_root: str | Path | None = None,
    config_path: str | Path | None = None,
    skill_root: str | Path | None = None,
    image_model: str = DEFAULT_MODEL,
    builtin_skill_path: str | Path | None = None,
    python_command: str | Path | None = None,
    environment: Mapping[str, str] | None = None,
    home: str | Path | None = None,
) -> InstallOptions:
    """Resolve and validate values shared by planning and application."""

    root = resolve_project_root(project_root)
    if not root.is_dir():
        raise InstallerError(f"project root is not a directory: {root}")
    required = (root / "SKILL.md", root / "pyproject.toml", root / "src" / "router_imagegen")
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise InstallerError(
            "project root is not a router-imagegen checkout; missing: "
            + ", ".join(missing)
        )
    path = resolve_config_path(config_path, environment=environment, home=home)
    skills = (
        Path(skill_root).expanduser().resolve(strict=False)
        if skill_root is not None
        else default_skill_root(home=home)
    )
    model = _validate_value(image_model, "image_model")
    builtin = (
        Path(builtin_skill_path).expanduser().resolve(strict=False)
        if builtin_skill_path is not None
        else discover_builtin_skill_path(
            codex_home=path.parent, environment=environment
        )
    )
    command = (
        Path(python_command).expanduser().resolve(strict=False)
        if python_command is not None
        else _default_python_command(root)
    )
    return InstallOptions(
        project_root=root,
        config_path=path,
        skill_root=skills,
        image_model=model,
        builtin_skill_path=builtin,
        python_command=command,
    )


def plan_install(
    *,
    project_root: str | Path | None = None,
    config_path: str | Path | None = None,
    skill_root: str | Path | None = None,
    image_model: str = DEFAULT_MODEL,
    builtin_skill_path: str | Path | None = None,
    python_command: str | Path | None = None,
    environment: Mapping[str, str] | None = None,
    home: str | Path | None = None,
) -> InstallPlan:
    """Create a side-effect-free installation plan."""

    options = build_install_options(
        project_root=project_root,
        config_path=config_path,
        skill_root=skill_root,
        image_model=image_model,
        builtin_skill_path=builtin_skill_path,
        python_command=python_command,
        environment=environment,
        home=home,
    )
    provider = validate_selected_provider(
        options.config_path, environment=environment
    )
    before = _read_text(options.config_path)
    block = render_managed_block(options)
    after = merge_managed_block(before, block, options)
    _parse_toml(after, options.config_path)
    link = options.skill_root / SKILL_NAME
    link_action = inspect_skill_link(link, options.project_root, operation="install")
    if link_action == "conflict":
        raise InstallerError(
            f"skill path already exists and is not a link to this checkout: {link}"
        )
    changes: list[FileChange] = []
    if before != after:
        changes.append(
            FileChange(
                options.config_path, "update", "managed MCP and skill TOML block"
            )
        )
    if link_action == "create":
        changes.append(
            FileChange(link, "create", f"link to {options.project_root}")
        )
    warnings: list[str] = []
    if options.builtin_skill_path is not None and not (
        options.builtin_skill_path / "SKILL.md"
    ).is_file():
        warnings.append(
            f"bundled imagegen skill was not found at "
            f"{options.builtin_skill_path}; adjust the disabled entry if needed"
        )
    if options.python_command is not None and not options.python_command.is_file():
        warnings.append(
            f"MCP Python executable was not found yet: {options.python_command}"
        )
    return InstallPlan(
        options=options,
        provider=provider,
        config_before=before,
        config_after=after,
        skill_link=link,
        skill_target=options.project_root,
        config_changed=before != after,
        link_action=link_action,
        changes=tuple(changes),
        warnings=tuple(warnings),
    )


def install(
    plan: InstallPlan | None = None,
    *,
    dry_run: bool = False,
    yes: bool = False,
    confirm: Callable[[InstallPlan], bool] | None = None,
    **kwargs: Any,
) -> OperationResult:
    """Apply an installation, requiring confirmation unless yes is true."""

    resolved = plan if plan is not None else plan_install(**kwargs)
    if dry_run:
        return OperationResult("install", resolved.changed, True, resolved)
    _require_confirmation(resolved, yes=yes, confirm=confirm)
    _apply_install(resolved)
    return OperationResult("install", resolved.changed, False, resolved)


def plan_uninstall(
    *,
    config_path: str | Path | None = None,
    skill_root: str | Path | None = None,
    project_root: str | Path | None = None,
    environment: Mapping[str, str] | None = None,
    home: str | Path | None = None,
) -> UninstallPlan:
    """Create a removal plan that touches only installer-owned resources."""

    path = resolve_config_path(config_path, environment=environment, home=home)
    before = _read_text(path) if path.is_file() else ""
    after = remove_managed_block(before, path)
    skills = (
        Path(skill_root).expanduser().resolve(strict=False)
        if skill_root is not None
        else default_skill_root(home=home)
    )
    link = skills / SKILL_NAME
    target = resolve_project_root(project_root)
    managed = bool(_managed_spans(before, path)) if before else False
    link_action = inspect_skill_link(
        link, target, operation="uninstall", owned=managed
    )
    if link_action == "conflict":
        raise InstallerError(f"refusing to remove non-managed skill path: {link}")
    changes: list[FileChange] = []
    if before != after:
        changes.append(
            FileChange(
                path, "update", "remove managed MCP and skill TOML block"
            )
        )
    if link_action == "remove":
        changes.append(FileChange(link, "remove", "managed skill link"))
    warnings: list[str] = []
    if not path.is_file():
        warnings.append(f"Codex config was not found; nothing to remove: {path}")
    return UninstallPlan(
        config_path=path,
        skill_link=link,
        skill_target=target,
        config_before=before,
        config_after=after,
        config_changed=before != after,
        link_action=link_action,
        changes=tuple(changes),
        warnings=tuple(warnings),
    )


def uninstall(
    plan: UninstallPlan | None = None,
    *,
    dry_run: bool = False,
    yes: bool = False,
    confirm: Callable[[UninstallPlan], bool] | None = None,
    **kwargs: Any,
) -> OperationResult:
    """Remove the managed TOML block and managed skill link."""

    resolved = plan if plan is not None else plan_uninstall(**kwargs)
    if dry_run:
        return OperationResult("uninstall", resolved.changed, True, resolved)
    _require_confirmation(resolved, yes=yes, confirm=confirm)
    _apply_uninstall(resolved)
    return OperationResult("uninstall", resolved.changed, False, resolved)


def render_managed_block(options: InstallOptions) -> str:
    """Render the installer-owned TOML MCP and skill block."""

    command = options.python_command or _default_python_command(
        options.project_root
    )
    lines = [
        START_MARKER,
        f"[mcp_servers.{MCP_SERVER_ID}]",
        "enabled = true",
        f"command = {_toml_string(str(command))}",
        'args = ["-m", "router_imagegen.mcp_server"]',
        f"cwd = {_toml_string(str(options.project_root))}",
        f"env = {{ ROUTER_IMAGE_MODEL = {_toml_string(options.image_model)} }}",
    ]
    if options.builtin_skill_path is not None:
        lines.extend(
            [
                "",
                "[[skills.config]]",
                f"path = {_toml_string(str(options.builtin_skill_path))}",
                "enabled = false",
            ]
        )
    lines.append(END_MARKER)
    return "\n".join(lines) + "\n"


def merge_managed_block(
    before: str, block: str, options: InstallOptions
) -> str:
    """Replace the existing managed block or append a new one safely."""

    matches = _managed_spans(before)
    if len(matches) > 1:
        raise InstallerError(
            "Codex config contains multiple router-imagegen managed blocks"
        )
    newline = _preferred_newline(before)
    rendered = block.replace("\r\n", "\n").replace("\n", newline)
    if matches:
        start, end = matches[0]
        _reject_unmanaged_conflicts(before[:start] + before[end:], options)
        return before[:start] + rendered + before[end:]
    _reject_unmanaged_conflicts(before, options)
    if not before:
        return rendered
    separator = newline if before.endswith(("\n", "\r")) else newline * 2
    return before + separator + rendered


def remove_managed_block(text: str, path: Path | None = None) -> str:
    """Remove one complete managed block, preserving all other TOML text."""

    matches = _managed_spans(text, path)
    if len(matches) > 1:
        raise InstallerError(
            "Codex config contains multiple router-imagegen managed blocks"
        )
    if not matches:
        return text
    start, end = matches[0]
    newline = _preferred_newline(text)
    # merge_managed_block adds one blank separator before an appended block.
    # Remove that owned separator while retaining the user's original trailing
    # newline(s).  A file that originally lacked a final newline gains one,
    # which is valid TOML and avoids joining adjacent syntax.
    if start and text[:start].endswith(newline):
        start -= len(newline)
    return text[:start] + text[end:]


def inspect_skill_link(
    link: str | Path,
    target: str | Path | None,
    *,
    operation: str,
    owned: bool = False,
) -> str:
    """Return create, keep, remove, missing, or conflict for a skill link."""

    link_path = Path(link)
    target_path = Path(target).resolve(strict=False) if target is not None else None
    if not os.path.lexists(link_path):
        return "create" if operation == "install" else "missing"
    if operation == "uninstall" and not owned:
        return "keep"
    if not _is_link_like(link_path):
        actual = _realpath(link_path)
        expected = _realpath(target_path) if target_path is not None else ""
        if actual and expected and actual == expected:
            # The checkout itself may live at ~/.agents/skills/router-imagegen.
            # It is already installed, but uninstall must never delete it.
            return "keep"
        return "conflict"
    actual = _realpath(link_path)
    expected = _realpath(target_path) if target_path is not None else ""
    if target_path is None or not actual or not expected or actual != expected:
        return "conflict"
    return "keep" if operation == "install" else "remove"


def create_skill_link(link: str | Path, target: str | Path) -> None:
    """Create a POSIX symlink or Windows directory junction safely."""

    link_path = Path(link)
    target_path = Path(target).expanduser().resolve(strict=False)
    action = inspect_skill_link(
        link_path, target_path, operation="install"
    )
    if action == "keep":
        return
    if action != "create":
        raise InstallerError(f"refusing to replace existing skill path: {link_path}")
    link_path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.symlink(str(target_path), str(link_path), target_is_directory=True)
        return
    try:
        os.symlink(str(target_path), str(link_path), target_is_directory=True)
    except (OSError, NotImplementedError):
        _validate_cmd_path(link_path)
        _validate_cmd_path(target_path)
        command = f'mklink /J "{link_path}" "{target_path}"'
        comspec = os.environ.get("COMSPEC", "cmd.exe")
        completed = subprocess.run(
            [comspec, "/d", "/s", "/c", command],
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()
            suffix = f": {detail}" if detail else ""
            raise InstallerError(
                f"could not create Windows skill junction {link_path}{suffix}"
            )


def remove_skill_link(
    link: str | Path,
    target: str | Path,
) -> None:
    """Remove only a verified symlink/junction, never its target."""

    link_path = Path(link)
    target_path = (
        Path(target).expanduser().resolve(strict=False)
        if target is not None
        else None
    )
    if not os.path.lexists(link_path):
        return
    action = inspect_skill_link(
        link_path,
        target_path,
        operation="uninstall",
        owned=True,
    )
    if action != "remove":
        raise InstallerError(f"refusing to remove non-managed skill path: {link_path}")
    try:
        link_path.unlink()
    except (OSError, IsADirectoryError):
        # A junction is removed with rmdir on some Python/Windows versions.
        # Recheck immediately so a swapped ordinary directory is never
        # recursively or blindly removed.
        if os.name == "nt" and _is_link_like(link_path):
            actual = _realpath(link_path)
            expected = _realpath(target_path)
            if actual and expected and actual == expected:
                os.rmdir(link_path)
                return
        if os.name == "nt":
            raise InstallerError(
                f"skill path changed while removing; refusing to remove {link_path}"
            )
        raise


def _validate_cmd_path(path: Path) -> None:
    # Paths are quoted for cmd.exe, but expansion/control metacharacters still
    # make a fallback junction command ambiguous.  Fail closed instead.
    if any(char in str(path) for char in "%!\r\n"):
        raise InstallerError(
            f"Windows path contains cmd.exe expansion characters: {path}"
        )


def atomic_write_text(path: str | Path, text: str) -> None:
    """Atomically replace a UTF-8 file and preserve its existing mode."""

    destination = Path(path).expanduser().resolve(strict=False)
    parent = destination.parent
    if not parent.is_dir():
        raise InstallerError(f"Codex config directory does not exist: {parent}")
    mode = (
        stat.S_IMODE(destination.stat().st_mode)
        if destination.exists()
        else 0o600
    )
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=str(parent)
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, destination)
        _fsync_directory(parent)
    except Exception:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def _apply_install(plan: InstallPlan) -> None:
    current = _read_text(plan.options.config_path)
    if current != plan.config_before:
        raise InstallerError(
            f"Codex config changed after planning: {plan.options.config_path}"
        )
    current_link_action = inspect_skill_link(
        plan.skill_link, plan.skill_target, operation="install"
    )
    if current_link_action != plan.link_action:
        raise InstallerError(f"skill path changed after planning: {plan.skill_link}")
    link_created = False
    try:
        if plan.link_action == "create":
            create_skill_link(plan.skill_link, plan.skill_target)
            link_created = True
        if plan.config_changed:
            atomic_write_text(plan.options.config_path, plan.config_after)
    except Exception:
        if link_created:
            try:
                remove_skill_link(plan.skill_link, plan.skill_target)
            except Exception:
                pass
        raise


def _apply_uninstall(plan: UninstallPlan) -> None:
    if plan.config_changed:
        current = _read_text(plan.config_path)
        if current != plan.config_before:
            raise InstallerError(
                f"Codex config changed after planning: {plan.config_path}"
            )
    current_link_action = inspect_skill_link(
        plan.skill_link,
        plan.skill_target,
        operation="uninstall",
        owned=bool(_managed_spans(plan.config_before, plan.config_path))
    )
    if current_link_action != plan.link_action:
        raise InstallerError(f"skill path changed after planning: {plan.skill_link}")
    link_removed = False
    if plan.link_action == "remove":
        remove_skill_link(plan.skill_link, plan.skill_target)
        link_removed = True
    try:
        if plan.config_changed and plan.config_path.is_file():
            atomic_write_text(plan.config_path, plan.config_after)
    except Exception:
        if link_removed:
            try:
                create_skill_link(plan.skill_link, plan.skill_target)
            except Exception as rollback_error:
                raise InstallerError(
                    f"config update failed and skill-link rollback failed: "
                    f"{rollback_error}"
                ) from None
        raise


def _require_confirmation(
    plan: InstallPlan | UninstallPlan,
    *,
    yes: bool,
    confirm: Callable[[Any], bool] | None,
) -> None:
    if yes or not plan.changed:
        return
    if confirm is not None:
        if confirm(plan):
            return
        raise InstallerConfirmationRequired("operation cancelled")
    if not sys.stdin.isatty():
        raise InstallerConfirmationRequired(
            "mutating operation requires yes=True (or --yes) "
            "in a non-interactive session"
        )
    answer = input(
        "Apply the planned router-imagegen changes? [y/N] "
    ).strip().lower()
    if answer not in {"y", "yes"}:
        raise InstallerConfirmationRequired("operation cancelled")


def _reject_unmanaged_conflicts(text: str, options: InstallOptions) -> None:
    parsed = _parse_toml(text, Path("<config>"))
    mcp_servers = parsed.get("mcp_servers")
    if isinstance(mcp_servers, dict) and MCP_SERVER_ID in mcp_servers:
        raise InstallerError(
            f"Codex config already contains an unmanaged MCP table for "
            f"{MCP_SERVER_ID!r}; review it manually before installing"
        )
    if options.builtin_skill_path is None:
        return
    expected = _normalise_path(options.builtin_skill_path)
    skills = parsed.get("skills")
    entries = skills.get("config") if isinstance(skills, dict) else None
    if not isinstance(entries, list):
        return
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry_path = entry.get("path")
        if (
            isinstance(entry_path, str)
            and _normalise_path(Path(entry_path)) == expected
        ):
            raise InstallerError(
                "Codex config already contains an unmanaged entry for the "
                "bundled imagegen skill; review it manually before installing"
            )


def _managed_spans(
    text: str, path: Path | None = None
) -> list[tuple[int, int]]:
    """Locate one ordered marker pair outside TOML multiline strings."""

    starts: list[int] = []
    ends: list[int] = []
    offset = 0
    multiline: str | None = None
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if multiline is None:
            if stripped == START_MARKER:
                starts.append(offset)
            elif stripped == END_MARKER:
                ends.append(offset + len(line))
        multiline = _update_multiline_state(line, multiline)
        offset += len(line)
    if len(starts) != len(ends) or len(starts) > 1:
        location = f": {path}" if path is not None else ""
        raise InstallerError(
            f"Codex config must contain exactly one complete managed block{location}"
        )
    if not starts:
        return []
    if starts[0] >= ends[0]:
        raise InstallerError("Codex config managed markers are out of order")
    return [(starts[0], ends[0])]


def _update_multiline_state(line: str, state: str | None) -> str | None:
    delimiters = ('"""', "'''")
    if state is not None:
        if _unescaped_count(line, state) % 2:
            return None
        return state
    candidates = [
        (line.find(delimiter), delimiter)
        for delimiter in delimiters
        if line.find(delimiter) >= 0
    ]
    if not candidates:
        return None
    _, delimiter = min(candidates)
    return delimiter if _unescaped_count(line, delimiter) % 2 else None


def _unescaped_count(value: str, delimiter: str) -> int:
    count = 0
    index = 0
    while True:
        index = value.find(delimiter, index)
        if index < 0:
            return count
        backslashes = 0
        cursor = index - 1
        while cursor >= 0 and value[cursor] == "\\":
            backslashes += 1
            cursor -= 1
        if backslashes % 2 == 0:
            count += 1
        index += len(delimiter)


def _is_link_like(path: Path) -> bool:
    if path.is_symlink() or os.path.islink(path):
        return True
    if os.name != "nt":
        return False
    try:
        attributes = os.lstat(path).st_file_attributes  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return False
    return bool(
        attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _realpath(path: Path) -> str:
    try:
        return os.path.normcase(os.path.realpath(path))
    except OSError:
        return ""


def _is_loopback_host(hostname: str | None) -> bool:
    if not hostname:
        return False
    if hostname.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def _default_python_command(project_root: Path) -> Path:
    if os.name == "nt":
        return (
            project_root / ".venv" / "Scripts" / "python.exe"
        ).resolve(strict=False)
    return (project_root / ".venv" / "bin" / "python").resolve(strict=False)


def _fsync_directory(path: Path) -> None:
    try:
        directory_fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    except OSError:
        pass
    finally:
        os.close(directory_fd)


def _read_text(path: Path) -> str:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return handle.read()
    except OSError as exc:
        raise InstallerError(f"could not read Codex config: {path}: {exc}") from None


def _parse_toml(text: str, path: Path) -> dict[str, Any]:
    parser = tomllib or tomli
    if parser is None:
        raise InstallerError(
            "TOML validation requires Python 3.11+ or the project's tomli dependency"
        )
    try:
        return parser.loads(text)
    except Exception:
        raise InstallerError(f"Codex config is not valid TOML: {path}") from None


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _normalise_path(path: Path) -> str:
    return os.path.normcase(
        os.path.normpath(str(path.expanduser().resolve(strict=False)))
    )


def _preferred_newline(text: str) -> str:
    if "\r\n" in text:
        return "\r\n"
    return "\n"


def _validate_value(value: str, field_name: str) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or any(ord(char) < 0x20 for char in value)
    ):
        raise InstallerError(
            f"{field_name} must be non-empty and contain no control characters"
        )
    return value.strip()


__all__ = [
    "DEFAULT_MODEL",
    "END_MARKER",
    "FileChange",
    "InstallOptions",
    "InstallPlan",
    "InstallerConfirmationRequired",
    "InstallerError",
    "MCP_SERVER_ID",
    "OperationResult",
    "ProviderInfo",
    "SKILL_NAME",
    "START_MARKER",
    "UninstallPlan",
    "atomic_write_text",
    "create_skill_link",
    "inspect_skill_link",
    "install",
    "merge_managed_block",
    "plan_install",
    "plan_uninstall",
    "remove_managed_block",
    "remove_skill_link",
    "render_managed_block",
    "resolve_codex_home",
    "resolve_config_path",
    "uninstall",
    "validate_selected_provider",
]
