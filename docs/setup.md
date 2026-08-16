# Setup Guide

This document contains the platform-specific setup and diagnostics omitted from
the short project README.

## Existing checkouts

The project can be installed from a clone or from an existing source directory.
The directory must contain `pyproject.toml`, `SKILL.md`, and
`src/router_imagegen`.

On macOS or Linux:

```bash
set -euo pipefail
PROJECT_ROOT="/absolute/path/to/router-imagegen"
cd "$PROJECT_ROOT"
python3 -c 'import sys; assert sys.version_info >= (3, 10), "Python 3.10+ is required"'
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e .
```

On Windows PowerShell:

```powershell
$ErrorActionPreference = "Stop"
$ProjectRoot = "C:\absolute\path\to\router-imagegen"
Set-Location $ProjectRoot
& py -3 -c "import sys; assert sys.version_info >= (3, 10), 'Python 3.10+ is required'"
py -3 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -e .
```

## Skill link

Codex discovers the repository through a user skill link.

macOS / Linux:

```bash
mkdir -p "$HOME/.agents/skills"
skill_link="$HOME/.agents/skills/router-imagegen"
if [ -e "$skill_link" ] && [ ! -L "$skill_link" ]; then
  printf 'A real directory already exists: %s\n' "$skill_link" >&2
  exit 1
fi
ln -sfn "$PWD" "$skill_link"
```

Windows PowerShell:

```powershell
$SkillLink = "$HOME\.agents\skills\router-imagegen"
New-Item -ItemType Directory -Force (Split-Path $SkillLink) | Out-Null
if (Test-Path -LiteralPath $SkillLink) {
  $item = Get-Item -LiteralPath $SkillLink -Force
  $target = (Resolve-Path -LiteralPath $SkillLink).Path
  $project = (Resolve-Path -LiteralPath (Get-Location).Path).Path
  if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -and ($target -eq $project)) {
    Write-Host "Junction already points to this checkout"
  } else {
    throw "The skill path exists and does not point to this checkout: $SkillLink"
  }
} else {
  New-Item -ItemType Junction -Path $SkillLink -Target (Get-Location).Path | Out-Null
}
```

If a link points to a different checkout, resolve that installation before
replacing it. Keep only one local image skill for the same workflow.

## User configuration

Codex reads provider settings from `${CODEX_HOME:-$HOME/.codex}/config.toml`.
Provider settings in a project-local `.codex/config.toml` are ignored by Codex.
The image client follows this lookup:

```text
model_provider
  -> model_providers.<selected-id>
       -> base_url
       -> experimental_bearer_token
```

`model_provider` is global to Codex. A profile or one-off CLI override is not
visible to this local MCP process, so keep the provider used for images in the
base user configuration and verify it before sending sensitive input.

### Creating the file

macOS / Linux:

```bash
CODEX_HOME_DIR="${CODEX_HOME:-$HOME/.codex}"
umask 077
mkdir -p "$CODEX_HOME_DIR"
touch "$CODEX_HOME_DIR/config.toml"
chmod 600 "$CODEX_HOME_DIR/config.toml"
${EDITOR:-nano} "$CODEX_HOME_DIR/config.toml"
```

Windows PowerShell:

```powershell
$CodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }
New-Item -ItemType Directory -Force $CodexHome | Out-Null
notepad (Join-Path $CodexHome "config.toml")
```

Back up an existing file and merge tables instead of replacing the whole file.
Keep one top-level `model_provider` and one table for each provider ID.

### Provider rules

The provider table must contain a complete `base_url` and a non-empty visible-ASCII
`experimental_bearer_token`. The client intentionally does not fall back to
`OPENAI_API_KEY`, `env_key`, command-backed `auth`, `auth.json`, keyring
credentials, or ChatGPT login credentials. `env_key` is rejected even when an
inline token is present; an inline token wins over an `auth` table.

If a provider ID contains a dot, quote the TOML table name:

```toml
model_provider = "my.router"

[model_providers."my.router"]
base_url = "https://router.example.com/v1"
experimental_bearer_token = "replace-with-your-provider-key"
```

### MCP merge rules

Use a stdio entry. Set `enabled = true`, an absolute Python executable path,
`args = ["-m", "router_imagegen.mcp_server"]`, and an absolute `cwd`.
`env_vars` is an allow-list for inherited variables; it does not assign values.

If an existing entry has an HTTP `url`, remove that transport field before using
`command`. Remove stale image-server entries that point to deleted modules, but
leave unrelated MCP servers unchanged.

The recommended limits are:

```toml
startup_timeout_sec = 30
tool_timeout_sec = 1500
```

The client defaults to one request attempt to avoid duplicate image charges.
Increase `ROUTER_IMAGE_MAX_ATTEMPTS` only when duplicate billing is acceptable.

## `CODEX_HOME` inheritance

The Codex desktop process must inherit a custom `CODEX_HOME` before it starts.
Adding `"CODEX_HOME"` to MCP `env_vars` only forwards an existing value.

macOS / Linux for the current launch environment:

```bash
export CODEX_HOME="$HOME/.codex-router"
```

Windows PowerShell, permanently for the current user:

```powershell
$CustomCodexHome = Join-Path $HOME ".codex-router"
[Environment]::SetEnvironmentVariable("CODEX_HOME", $CustomCodexHome, "User")
$env:CODEX_HOME = $CustomCodexHome
```

After changing the variable, quit and reopen Codex. GUI launchers on macOS may
not source `.zshrc`; use the default home or configure the application launch
environment explicitly.

## Disabling the bundled skill

Find the directory containing the bundled `imagegen/SKILL.md` and use that
directory as the `skills.config.path` value. Do not point to the file itself.

macOS / Linux:

```bash
CODEX_HOME_DIR="${CODEX_HOME:-$HOME/.codex}"
IMAGEGEN_SKILL_DIR="$CODEX_HOME_DIR/skills/.system/imagegen"
test -f "$IMAGEGEN_SKILL_DIR/SKILL.md" || {
  echo "Bundled imagegen skill not found under $CODEX_HOME_DIR" >&2
  find "$CODEX_HOME_DIR" -path '*/skills/.system/imagegen/SKILL.md' -print >&2
  exit 1
}
printf 'Use this path in config.toml: %s\n' "$IMAGEGEN_SKILL_DIR"
```

Windows PowerShell:

```powershell
$CodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }
$ImagegenSkillDir = Join-Path $CodexHome "skills\.system\imagegen"
if (-not (Test-Path (Join-Path $ImagegenSkillDir "SKILL.md"))) {
  Get-ChildItem -Path $CodexHome -Filter "SKILL.md" -Recurse -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -match "[\\/]skills[\/]\.system[\/]imagegen[\/]SKILL\.md$" } |
    Select-Object -ExpandProperty FullName
  throw "Bundled imagegen skill not found at the expected path"
}
Write-Host "Use this path in config.toml: $ImagegenSkillDir"
```

After adding `enabled = false`, quit and reopen Codex. A new conversation alone
does not reliably reload skill directories or MCP processes.

## Diagnostics

Run from the project root:

```bash
.venv/bin/router-imagegen capabilities
.venv/bin/router-imagegen generate --prompt "test" --dry-run
```

Both commands read the provider config without sending an image request. The
output shows the selected provider and credential source, never the token value.

For a connected MCP, check `/mcp`, then call `get_image_capabilities`. It should
report the expected provider and `credential_configured: true`.

Common failures:

- A provider error usually means `model_provider`, the provider table, or the
  inline token is missing or inconsistent.
- A missing MCP usually means `command`, `cwd`, or the virtual environment path
  is wrong, or the server was not reloaded after editing config.
- A 404 means the provider does not expose the expected Image API root.
- An edit rejection means the input is not a valid PNG/JPEG/WebP, the mask is
  not an alpha PNG matching the first image, or a file exceeds the local limit.
