#!/usr/bin/env python3
"""Install or uninstall the router-imagegen Codex integration.

This entry point is intentionally stdlib-only until the project environment is
ready. Run it from a checked-out repository:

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


def _venv_python(project_root: Path) -> Path:
    if os.name == "nt":
        return project_root / ".venv" / "Scripts" / "python.exe"
    return project_root / ".venv" / "bin" / "python"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="router-imagegen-install",
        description="Install or uninstall router-imagegen for Codex.",
    )
    commands = parser.add_subparsers(dest="operation", required=True)

    install = commands.add_parser("install", help="configure Codex and install the skill")
    _add_common_options(install)
    install.add_argument(
        "--image-model",
        default="gpt-image-2",
        help="image model passed to the MCP server (default: gpt-image-2)",
    )
    install.add_argument(
        "--no-bootstrap",
        action="store_true",
        help="do not create or update the project virtual environment",
    )
    install.add_argument(
        "--builtin-skill-path",
        help="path to the bundled imagegen skill directory",
    )

    uninstall = commands.add_parser(
        "uninstall",
        help="remove only router-imagegen-managed Codex entries",
    )
    _add_common_options(uninstall)

    return parser


def _add_common_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--project-root",
        default=str(PROJECT_ROOT),
        help="router-imagegen checkout (default: this checkout)",
    )
    parser.add_argument(
        "--config",
        dest="config_path",
        help="Codex config.toml path (default: CODEX_HOME or ~/.codex)",
    )
    parser.add_argument(
        "--skill-root",
        help="user skill root (default: ~/.agents/skills)",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="confirm filesystem/configuration changes",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show changes without writing files or installing packages",
    )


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


def _confirm_bootstrap(plan: object, venv_python: Path, *, yes: bool) -> None:
    if yes:
        return
    if not sys.stdin.isatty():
        raise RuntimeError(
            "installation may modify Codex config, create a skill link, and "
            "install packages; rerun with --yes in a non-interactive session"
        )
    print(f"  bootstrap: create/update {venv_python.parent.parent}")
    answer = input("Apply these changes and install dependencies? [y/N] ").strip().lower()
    if answer not in {"y", "yes"}:
        raise RuntimeError("installation cancelled")


def _bootstrap(project_root: Path, venv_python: Path) -> None:
    if not venv_python.is_file():
        print(f"creating virtual environment: {venv_python.parent.parent}")
        subprocess.run(
            [sys.executable, "-m", "venv", str(venv_python.parent.parent)],
            cwd=project_root,
            check=True,
        )
    print("installing router-imagegen dependencies")
    subprocess.run(
        [str(venv_python), "-m", "pip", "install", "-e", str(project_root)],
        cwd=project_root,
        check=True,
    )


def _install(args: argparse.Namespace, installer: ModuleType) -> int:
    project_root = Path(args.project_root).expanduser().resolve(strict=False)
    venv_python = _venv_python(project_root)
    plan = installer.plan_install(
        project_root=project_root,
        config_path=args.config_path,
        skill_root=args.skill_root,
        image_model=args.image_model,
        builtin_skill_path=args.builtin_skill_path,
        python_command=venv_python,
    )
    _print_plan("install", plan)

    if args.dry_run:
        if not args.no_bootstrap:
            print(f"  would bootstrap: {venv_python.parent.parent}")
        return 0

    if args.no_bootstrap and not venv_python.is_file():
        raise RuntimeError(
            f"virtual environment not found: {venv_python}; "
            "remove --no-bootstrap or create it first"
        )
    needs_bootstrap = not args.no_bootstrap
    _confirm_bootstrap(plan, venv_python, yes=args.yes)
    if needs_bootstrap:
        _bootstrap(project_root, venv_python)

    # Re-plan after bootstrap so the MCP command path and config contents are
    # checked against the files that will actually be written.
    plan = installer.plan_install(
        project_root=project_root,
        config_path=args.config_path,
        skill_root=args.skill_root,
        image_model=args.image_model,
        builtin_skill_path=args.builtin_skill_path,
        python_command=venv_python,
    )
    installer.install(plan, yes=True)
    print("install complete; restart Codex to reload the skill and MCP")
    return 0


def _uninstall(args: argparse.Namespace, installer: ModuleType) -> int:
    plan = installer.plan_uninstall(
        project_root=args.project_root,
        config_path=args.config_path,
        skill_root=args.skill_root,
    )
    _print_plan("uninstall", plan)
    if args.dry_run:
        return 0
    installer.uninstall(plan, yes=args.yes)
    print("uninstall complete; the checkout and virtual environment were kept")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    installer = _load_installer()
    try:
        if args.operation == "install":
            return _install(args, installer)
        return _uninstall(args, installer)
    except (installer.InstallerError, OSError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
