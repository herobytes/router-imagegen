from __future__ import annotations

import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from router_imagegen.installer import (
    InstallerConfirmationRequired,
    InstallerError,
    install,
    plan_install,
    plan_uninstall,
    uninstall,
)


class InstallerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.config_path = self.root / "codex" / "config.toml"
        self.config_path.parent.mkdir()
        self.original_config = (
            'model_provider = "primary_router"\n\n'
            "[model_providers.primary_router]\n"
            'base_url = "https://images.example/v1"\n'
            'experimental_bearer_token = "test-key"\n'
        )
        self.config_path.write_text(self.original_config, encoding="utf-8")
        self.skill_root = self.root / "skills"
        self.builtin_skill = self.root / "codex" / "skills" / ".system" / "imagegen"
        self.builtin_skill.mkdir(parents=True)
        (self.builtin_skill / "SKILL.md").write_text("system", encoding="utf-8")
        self.project_root = Path(__file__).resolve().parents[1]
        self.python_command = Path(sys.executable)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def plan(self):
        return plan_install(
            project_root=self.project_root,
            config_path=self.config_path,
            skill_root=self.skill_root,
            builtin_skill_path=self.builtin_skill,
            python_command=self.python_command,
        )

    def test_install_is_idempotent_and_uninstall_preserves_user_config(self) -> None:
        first = self.plan()
        self.assertTrue(first.changed)
        install(first, yes=True)

        installed = self.config_path.read_text(encoding="utf-8")
        parsed = tomllib.loads(installed)
        self.assertEqual(
            parsed["mcp_servers"]["router_image"]["env"]["ROUTER_IMAGE_MODEL"],
            "gpt-image-2",
        )
        self.assertFalse(parsed["skills"]["config"][0]["enabled"])
        link = self.skill_root / "router-imagegen"
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.resolve(), self.project_root.resolve())

        second = self.plan()
        self.assertFalse(second.changed)
        install(second, yes=True)

        removed = plan_uninstall(
            project_root=self.project_root,
            config_path=self.config_path,
            skill_root=self.skill_root,
        )
        self.assertTrue(removed.changed)
        uninstall(removed, yes=True)
        self.assertEqual(
            self.config_path.read_text(encoding="utf-8"),
            self.original_config,
        )
        self.assertFalse(link.exists() or link.is_symlink())
        self.assertTrue(self.project_root.exists())

    def test_dry_run_does_not_write_or_link(self) -> None:
        plan = self.plan()
        install(plan, dry_run=True)
        self.assertEqual(
            self.config_path.read_text(encoding="utf-8"),
            self.original_config,
        )
        self.assertFalse((self.skill_root / "router-imagegen").exists())

    def test_unmanaged_mcp_conflict_fails_closed(self) -> None:
        conflict = self.original_config + (
            "\n[mcp_servers.router_image]\n"
            'command = "/some/other/python"\n'
        )
        self.config_path.write_text(conflict, encoding="utf-8")
        with self.assertRaisesRegex(InstallerError, "unmanaged MCP"):
            self.plan()
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), conflict)

    def test_invalid_toml_is_not_modified(self) -> None:
        invalid = self.original_config + "\n[broken\n"
        self.config_path.write_text(invalid, encoding="utf-8")
        with self.assertRaisesRegex(InstallerError, "valid TOML"):
            self.plan()
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), invalid)

    def test_missing_provider_credential_is_rejected_without_secret_output(self) -> None:
        invalid = self.original_config.replace(
            'experimental_bearer_token = "test-key"\n', ""
        )
        self.config_path.write_text(invalid, encoding="utf-8")
        with self.assertRaisesRegex(InstallerError, "experimental_bearer_token"):
            self.plan()

    def test_noninteractive_mutation_requires_confirmation(self) -> None:
        plan = self.plan()
        with mock.patch("router_imagegen.installer.sys.stdin.isatty", return_value=False):
            with self.assertRaises(InstallerConfirmationRequired):
                install(plan)

    def test_foreign_skill_path_is_never_replaced(self) -> None:
        link = self.skill_root / "router-imagegen"
        link.parent.mkdir(parents=True)
        foreign = self.root / "foreign"
        foreign.mkdir()
        link.symlink_to(foreign, target_is_directory=True)
        with self.assertRaisesRegex(InstallerError, "not a link to this checkout"):
            self.plan()
        self.assertEqual(link.resolve(), foreign.resolve())

    def test_uninstall_keeps_unowned_skill_link(self) -> None:
        link = self.skill_root / "router-imagegen"
        link.parent.mkdir(parents=True)
        foreign = self.root / "foreign"
        foreign.mkdir()
        link.symlink_to(foreign, target_is_directory=True)
        plan = plan_uninstall(
            project_root=self.project_root,
            config_path=self.config_path,
            skill_root=self.skill_root,
        )
        self.assertFalse(plan.changed)
        uninstall(plan, yes=True)
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.resolve(), foreign.resolve())


if __name__ == "__main__":
    unittest.main()
