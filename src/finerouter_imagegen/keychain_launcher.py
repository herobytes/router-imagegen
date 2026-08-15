"""Launch the MCP server with a FineRouter key from macOS Keychain."""

from __future__ import annotations

import getpass
import os
import subprocess
import sys


DEFAULT_KEYCHAIN_SERVICE = "finerouter-imagegen"


def load_api_key_from_keychain() -> str:
    if sys.platform != "darwin":
        raise RuntimeError("the Keychain launcher is available only on macOS")
    service = os.getenv("FINEROUTER_KEYCHAIN_SERVICE", DEFAULT_KEYCHAIN_SERVICE)
    account = os.getenv("FINEROUTER_KEYCHAIN_ACCOUNT", getpass.getuser())
    result = subprocess.run(
        [
            "/usr/bin/security",
            "find-generic-password",
            "-a",
            account,
            "-s",
            service,
            "-w",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    api_key = result.stdout.strip()
    if result.returncode != 0 or not api_key:
        raise RuntimeError(
            f"FineRouter key was not found in macOS Keychain service {service!r} "
            f"for account {account!r}"
        )
    os.environ["FINEROUTER_API_KEY"] = api_key
    return api_key


def main() -> None:
    load_api_key_from_keychain()
    from .mcp_server import main as run_mcp_server

    run_mcp_server()


if __name__ == "__main__":
    main()
