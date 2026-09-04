---
name: router-imagegen
description: 通过 Codex 用户级 config.toml 顶层 model_provider 选中的 OpenAI-compatible provider 执行 AI 光栅图片生成或编辑。用户明确要生图、生成图片、画一张位图、制作 AI 海报视觉、改图、修图、局部重绘、抠图、换背景、参考图生成、多图合成、图片变体或批量出图时使用。Use to execute bitmap generation, editing, masked inpainting, multi-reference compositing, variants, and batches through the provider selected in the base Codex user configuration. Do not trigger for API/model documentation or troubleshooting alone, deterministic charts/diagrams, format conversion, SVG/vector/code-native graphics, or design-tool operations.
---

# Router Image Generation

Route bitmap generation and editing through the provider selected by the
top-level `model_provider` in the base Codex user configuration. Do not depend on the host's built-in
`image_gen` registration or the user's ChatGPT plan.

Assume installation followed `README.md` and disabled the bundled system
`imagegen` skill. Codex has no skill-priority field. When both skills remain
enabled, tell the user to complete the disable-and-restart step or invoke
`$router-imagegen` explicitly.

## Installation

When the user explicitly asks to install or remove this skill, run the local
checkout's `scripts/install.py`. The script owns the MCP and skill entries it
writes and never changes the selected provider or its credential. Use
`python3 scripts/install.py install` on macOS/Linux or
`py -3 scripts/install.py install` on Windows; use `uninstall` to remove the
managed entries. Do not execute installer code directly from a remote URL.

## Execution Order

1. Prefer the configured `router_image` MCP tools:
   - Use `generate_image` for a new image or variants of one prompt.
   - Use `edit_image` when an existing image must be changed, preserved,
     masked, combined, or used as a high-fidelity source.
   - Use `get_image_capabilities` only for setup diagnostics.
2. Never invoke the host `image_gen` tool or bundled `imagegen` workflow for
   requests handled by this skill.
3. If the MCP server is unavailable, use this skill's installed CLI. Resolve
   the absolute directory containing this loaded `SKILL.md`; do not assume a
   `SKILL_ROOT` variable already exists.

macOS/Linux:

```bash
SKILL_ROOT="/absolute/path/to/router-imagegen"
"$SKILL_ROOT/.venv/bin/router-imagegen" generate --help
```

Windows:

```powershell
$SkillRoot = "C:\absolute\path\to\router-imagegen"
& "$SkillRoot\.venv\Scripts\router-imagegen.exe" generate --help
```

Replace `generate` with `edit` or `generate-batch` for the selected
operation and supply the request arguments described below.

Do not create a one-off API script. If neither MCP nor CLI is available, report
the missing installation or configuration precisely.

## Choose The Operation

- With no image input, generate.
- With images supplied for style, layout, mood, subject, or product reference,
  edit with all references so the provider receives them through the edits
  endpoint.
- For any request that must preserve and change an existing image, edit.
- With a mask, edit; apply the mask to the first input image.
- For multiple variants of one prompt, make one generate/edit call with `n`
  from 1 to 10.
- For distinct assets or prompts, make one MCP call per asset.
- Use CLI `generate-batch` only for a large explicit generation batch without
  input images.
- For multiple edit targets, call `edit_image` or CLI `edit` once per target.
  Never route bulk edits through `generate-batch`.

For every input image, state its role by order in the prompt, for example:
`Image 1: edit target; Image 2: style reference; Image 3: compositing source`.

Use the absolute local path supplied by the host for each attachment. Do not
invent or infer a temporary path. If the host shows an image inline without a
readable path, explain that the local MCP needs a file path and ask the user to
attach or save the file in scope.

## Workflow

1. Determine whether the deliverable is a preview or a project asset.
2. Collect the prompt, exact text, constraints, avoid list, desired size, and
   all image paths. Ask only when a missing detail blocks a correct result.
3. Inspect local edit targets with `view_image` when visual invariants matter.
4. Shape the prompt with
   [references/prompting.md](references/prompting.md). Preserve a detailed user
   prompt; add only useful composition or production detail to a generic one.
5. Call `generate_image` or `edit_image`. For project assets, pass an
   absolute `output_dir` inside the project and a semantic `filename`. For
   previews, allow the MCP default under
   `$CODEX_HOME/generated_images/router-imagegen`.
6. Inspect every result for subject, composition, exact text, edit invariants,
   unwanted artifacts, and alpha when transparency was requested.
7. Iterate with one targeted change while repeating all invariants.
8. Render final images inline. Report saved paths, final prompts, operation,
   model, selected provider, and whether MCP or CLI was used.

Never overwrite an existing project asset unless the user explicitly asks.
The MCP creates `-v2`, `-v3`, and later versions. The CLI fails on
collisions unless `--force` is explicitly supplied.

## Prompt Rules

- Order details as scene/backdrop, subject, important details, constraints, and
  intended use.
- Quote exact image text and require verbatim rendering with no extra text.
- For edits, say `change only X; keep Y unchanged` and repeat invariants on
  every retry.
- For multiple images, identify each by index and explain how they interact.
- Do not add characters, objects, brands, slogans, palettes, or story beats the
  user did not imply.
- Treat mask boundaries as prompt-guided, not guaranteed pixel-perfect edges.
- Require a transparent PNG mask compatible with the first input image.
  Transparent areas mark where the model may edit. Confirm size and alignment.
- For production-critical poster text, generate a text-free or minimal-text
  bitmap first, then use deterministic typography in an appropriate design or
  code tool.
- Use this skill for UI mockups, diagrams, charts, workflows, or logos only
  when the user explicitly wants an AI-generated raster concept. Route precise,
  editable, or code-native deliverables to a deterministic tool.

## Model And Output Controls

Defaults are `gpt-image-2`, `size=auto`, `quality=medium`, `n=1`, and
PNG. The selected provider ultimately determines model and parameter support.

- Use `quality=low` for quick drafts and `medium` or `high` for finals,
  dense text, identity-sensitive edits, or high-resolution output.
- Override the default model when the selected provider uses another image
  model. Never switch models silently.
- Common `gpt-image-2` sizes include `1024x1024`, `1536x1024`,
  `1024x1536`, `2048x2048`, `2048x1152`, `3840x2160`, and
  `2160x3840`.
- Do not pass `input_fidelity` to `gpt-image-2`; its inputs are already
  treated as high fidelity.
- Require explicit provider/model support before requesting transparency.
- Use PNG, JPEG, or WebP. Apply compression only to JPEG or WebP.

MCP parameter names are exact:
`generate_image(prompt, model, size, quality, n, background, output_format,
output_compression, output_dir, filename)`. `edit_image` adds
`images`, `mask`, and `input_fidelity`. `images` is an ordered list of
absolute local paths. A single `filename` with `n > 1` produces numbered
siblings.

This skill and its local client do not implement content moderation or send a
moderation mode with image requests. The selected provider and Codex host may
still apply their own policies and return a refusal; report those provider or
host errors accurately rather than presenting them as a local skill decision.

## CLI Examples

Generate:

```bash
"$SKILL_ROOT/.venv/bin/router-imagegen" generate \
  --prompt "A gray tabby cat sitting by a window, no text, no watermark" \
  --size 1024x1024 \
  --out /absolute/path/to/project/output/router-imagegen/tabby-cat.png
```

For variants of the same prompt, add `--n 5` (or another value from 1 to 10)
to one `generate` or `edit` command.

Edit with multiple references and a mask:

```bash
"$SKILL_ROOT/.venv/bin/router-imagegen" edit \
  --image /absolute/path/base.png \
  --image /absolute/path/style.png \
  --mask /absolute/path/mask.png \
  --prompt "Image 1 is the edit target; Image 2 is the style reference. Change only the masked background; preserve the subject, crop, and lighting." \
  --out /absolute/path/to/project/output/router-imagegen/base-edited.png
```

Batch:

```bash
"$SKILL_ROOT/.venv/bin/router-imagegen" generate-batch \
  --input "$SKILL_ROOT/examples/prompts.jsonl" \
  --out-dir /absolute/path/to/project/output/router-imagegen/batch \
  --concurrency 5
```

For a preview-only CLI fallback, save under
`$CODEX_HOME/generated_images/router-imagegen`. When `CODEX_HOME` is unset,
use `$HOME/.codex/generated_images/router-imagegen`. Use the equivalent
`$env:CODEX_HOME` or `$HOME\.codex` path on Windows.

## Configuration Boundary

Read [README.md](README.md) only for installation, active-provider setup,
optional runtime settings, bundled-skill disablement, or troubleshooting.

The MCP and CLI load only the user-level
`${CODEX_HOME:-$HOME/.codex}/config.toml`. They read the top-level
`model_provider`, then use
`model_providers.<selected-id>.base_url` and
`model_providers.<selected-id>.experimental_bearer_token`. They do not read a
credential environment variable, provider command auth, login credential,
`auth.json`, or keyring. Never ask the user to paste a key into chat. Keep
tokens out of prompts, commands, Git, and shared configuration.

Codex does not expose session-only `--profile` or `--config/-c` overrides to
this local MCP. Never claim those overrides are reflected here. Before sending
sensitive input when such overrides may be active, call
`get_image_capabilities` and confirm the reported provider with the user.
