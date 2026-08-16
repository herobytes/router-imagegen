# Migration Guide

Use this checklist when replacing another local image-generation skill or MCP
server with `router-imagegen`.

## 1. Remove stale registrations

Open the user-level `${CODEX_HOME:-$HOME/.codex}/config.toml` and remove image-related
MCP tables that point to deleted projects, old virtual environments, or modules
that no longer exist. Keep unrelated MCP servers. The image-related entries
should contain only:

```toml
[mcp_servers.router_image]
enabled = true
command = "/absolute/path/to/router-imagegen/.venv/bin/python"
args = ["-m", "router_imagegen.mcp_server"]
cwd = "/absolute/path/to/router-imagegen"
```

If the old table uses HTTP transport, remove its `url` and HTTP-only fields
before adding the stdio fields above. Do not keep both `url` and `command`.

## 2. Remove duplicate skills

Remove or move old image skill directories and links from:

- macOS / Linux: `~/.agents/skills`
- Windows: `$HOME\.agents\skills`

Do not solve a conflict by renaming an old skill and leaving it in the same
skills root; Codex can still discover it. Keep the `router-imagegen` link and
the bundled system files intact.

## 3. Configure the replacement

Follow the [README configuration](../README.md#配置) and then:

1. Run `capabilities` and `generate --dry-run`.
2. Restart Codex and confirm `router_image` is connected.
3. Call `$router-imagegen` explicitly once.
4. Set the bundled skill override to `enabled = false` and restart Codex again.
5. Test a natural-language request such as `生成一只猫`.

The final step makes a real provider request. Keep a recoverable backup of the old
installation until the explicit and natural-language checks both pass; remove the
old installation after verification.
