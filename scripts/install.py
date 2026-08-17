#!/usr/bin/env python3
"""Install or uninstall the router-imagegen Codex integration.

Run this file from a checked-out repository:

    python3 scripts/install.py install
    python3 scripts/install.py uninstall
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType


PROJECT_ROOT = Path(__file__).resolve().parents[1]
INSTALLER_PATH = PROJECT_ROOT / "src" / "router_imagegen" / "installer.py"
DEFAULT_MODEL = "gpt-image-2"


def _venv_python() -> Path:
    if os.name == "nt":
        return PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
    return PROJECT_ROOT / ".venv" / "bin" / "python"


def _load_installer() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "_router_imagegen_installer_bootstrap",
        INSTALLER_PATH,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load installer: {INSTALLER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="router-imagegen-install",
        description="Install or uninstall router-imagegen for Codex.",
    )
    commands = parser.add_subparsers(dest="operation", required=True)
    install = commands.add_parser("install", help="configure Codex and install the skill")
    install.add_argument(
        "--image-model",
        default=DEFAULT_MODEL,
        help="image model passed to the MCP server (default: gpt-image-2)",
    )
    commands.add_parser(
        "uninstall",
        help="remove router-imagegen-managed Codex entries",
    )
    return parser


def _bootstrap() -> Path:
    python = _venv_python()
    if not python.is_file():
        print(f"creating virtual environment: {python.parent.parent}")
        subprocess.run(
            [sys.executable, "-m", "venv", str(PROJECT_ROOT / ".venv")],
            cwd=PROJECT_ROOT,
            check=True,
        )
    print("installing router-imagegen")
    subprocess.run(
        [str(python), "-m", "pip", "install", "-e", str(PROJECT_ROOT)],
        cwd=PROJECT_ROOT,
        check=True,
    )
    return python


def _run_installed_cli(python: Path, operation: str, image_model: str | None = None) -> int:
    command = [str(python), "-m", "router_imagegen.cli", operation]
    if image_model is not None and image_model != DEFAULT_MODEL:
        command.extend(["--image-model", image_model])
    completed = subprocess.run(command, cwd=PROJECT_ROOT, check=False)
    return completed.returncode


def _print_plan(operation: str, plan: object) -> None:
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


def _uninstall_without_venv(installer: ModuleType) -> int:
    plan = installer.plan_uninstall(project_root=PROJECT_ROOT)
    _print_plan("uninstall", plan)
    installer.uninstall(plan)
    print("uninstall complete; the checkout and virtual environment were kept")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.operation == "install":
            python = _bootstrap()
            return _run_installed_cli(python, "install", args.image_model)

        python = _venv_python()
        if python.is_file():
            return _run_installed_cli(python, "uninstall")
        return _uninstall_without_venv(_load_installer())
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
