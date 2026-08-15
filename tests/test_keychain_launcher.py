from __future__ import annotations

import os
import unittest
from subprocess import CompletedProcess
from unittest import mock

from finerouter_imagegen.keychain_launcher import load_api_key_from_keychain


class KeychainLauncherTests(unittest.TestCase):
    def test_loads_key_without_printing_it(self) -> None:
        completed = CompletedProcess(args=[], returncode=0, stdout="secret-key\n", stderr="")
        with (
            mock.patch("finerouter_imagegen.keychain_launcher.sys.platform", "darwin"),
            mock.patch(
                "finerouter_imagegen.keychain_launcher.subprocess.run",
                return_value=completed,
            ) as run,
            mock.patch.dict(os.environ, {}, clear=True),
        ):
            self.assertEqual(load_api_key_from_keychain(), "secret-key")
            self.assertEqual(os.environ["FINEROUTER_API_KEY"], "secret-key")
        self.assertNotIn("secret-key", " ".join(run.call_args.args[0]))

    def test_rejects_non_macos(self) -> None:
        with mock.patch("finerouter_imagegen.keychain_launcher.sys.platform", "win32"):
            with self.assertRaisesRegex(RuntimeError, "only on macOS"):
                load_api_key_from_keychain()


if __name__ == "__main__":
    unittest.main()
