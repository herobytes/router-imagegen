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
3. Do not call Luna or another model solely to select an image model or quality.
   Make that routing decision directly from the rules below.
4. If the MCP server is unavailable, use this skill's installed CLI. Resolve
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

If the user's text does not make each input image's role clear enough to execute
the edit, ask the user. Do not infer roles and insert them into the prompt.

Use the absolute local path supplied by the host for each attachment. Do not
invent or infer a temporary path. If the host shows an image inline without a
readable path, explain that the local MCP needs a file path and ask the user to
attach or save the file in scope.

## Workflow

1. Determine whether the deliverable is a preview or a project asset.
2. Identify the user's exact image prompt and all image paths. Treat the prompt
   as immutable content; ask only when a missing detail blocks execution.
3. Inspect local edit targets with `view_image` when visual invariants matter.
4. Analyze the prompt without changing it, then choose `model_profile` and
   quality using the routing rules below. Pass a concrete model only when the
   user explicitly names one; otherwise omit `model` so a configured pin or
   automatic routing is honored.
5. Call `generate_image` or `edit_image` with the user's prompt unchanged except
   for removing surrounding whitespace. For project assets, pass an
   absolute `output_dir` inside the project and a semantic `filename`. For
   previews, allow the MCP default under
   `$CODEX_HOME/generated_images/router-imagegen`.
6. Inspect every result for subject, composition, exact text, edit invariants,
   unwanted artifacts, and alpha when transparency was requested.
7. Reuse the same prompt for retries. Change it only after the user explicitly
   approves revised wording.
8. Render final images inline. Report saved paths, the exact prompt sent, operation,
   model, selected provider, and whether MCP or CLI was used.

Never overwrite an existing project asset unless the user explicitly asks.
The MCP creates `-v2`, `-v3`, and later versions. The CLI fails on
collisions unless `--force` is explicitly supplied.

## Prompt Fidelity

- Preserve every word, internal line break, language, spelling, and constraint
  in the user's prompt. Remove surrounding whitespace only.
- Never silently translate, summarize, reorder, expand, or add style terms,
  negative prompts, safety wording, image-role labels, or edit invariants.
- Parse requested model, quality, size, format, and output destination into
  separate parameters without deleting those words from the prompt.
- If input-image roles or an edit boundary are ambiguous, ask the user instead
  of resolving the ambiguity through hidden prompt changes.
- Only when the user explicitly asks to optimize, rewrite, expand, or translate
  the prompt may you read [references/prompting.md](references/prompting.md) and
  propose different wording. Report the exact revised prompt before sending it.
- Explicit CLI structured fields also authorize structured augmentation. The
  base prompt and supplied field values must still be preserved without invention.

## Model And Output Controls

Model selection defaults to `auto`; size defaults to `auto`, generation quality
to `medium`, edit quality to `high`, `n=1`, and output to PNG. The selected
provider ultimately determines model and parameter support.

Model precedence is a model explicitly named by the user in the tool/CLI call,
then `ROUTER_IMAGE_MODEL`, then automatic routing. An explicit `model=auto`
requests automatic routing for that call even when a global model is pinned.
When the user does not name a model, omit the parameter and express the routing
intent with the local `model_profile` parameter:

- `auto`: generate with `gpt-image-2.5-flare`; edit with
  `gpt-image-2.5-sunburst`.
- `speed`: use Flare for generation or editing.
- `precision`: use Sunburst for generation or editing. Select it for exact
  text, layout, identity, product, compositing, or preservation-sensitive work.
- A fixed `ROUTER_IMAGE_MODEL` takes precedence over `model_profile`. Do not
  override that pin unless the user explicitly names another model or requests
  `model=auto` for the current call.
- Never silently fall back to another model after a provider error.

- Use `low` only for an explicitly requested quick draft or low-cost pass.
- Use `medium` for ordinary generation and previews.
- Use `high` for ordinary final generation and preservation-sensitive edits;
  this is the edit default.
- Use `xhigh` for precision-critical final text, layout, identity, product, or
  composition work. Use `max` only when the user explicitly requests the
  highest quality.
- `xhigh` and `max` are image quality settings; they are not Codex
  reasoning-effort settings. This skill cannot change the
  current Codex model or reasoning effort through an image tool call.
- Common sizes include `1024x1024`, `1536x1024`, `1024x1536`, `2048x2048`,
  `2048x1152`, `3840x2160`, and `2160x3840`.
- The local client does not gate size, quality, or `input_fidelity` by model
  name. Whatever model is configured is used as-is; the provider decides which
  options it accepts. Report a provider rejection instead of retrying with
  different settings silently.
- Transparent output support is decided by the provider and model; pass
  `background=transparent` when the user asks for it.
- Use PNG, JPEG, or WebP. Apply compression only to JPEG or WebP.

MCP parameter names are exact:
`generate_image(prompt, model, model_profile, size, quality, n, background, output_format,
output_compression, output_dir, filename)`. `edit_image` adds
`images`, `mask`, and `input_fidelity`. `images` is an ordered list of
absolute local paths. A single `filename` with `n > 1` produces numbered
siblings.

When `model` is omitted, the client first honors `ROUTER_IMAGE_MODEL`; when it
is explicitly `auto`, profile routing is forced. Both paths resolve to a
concrete model before sending the request. The provider receives neither
`model=auto` nor `model_profile`.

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

CLI prompts pass through unchanged by default. `--augment` explicitly enables
structured prompt formatting; supplying structured prompt fields also opts in.
The compatibility flag `--no-augment` forces pass-through even when fields are
present.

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

`ROUTER_IMAGE_MODEL=auto` enables operation-based routing. Set it to a concrete
provider model only when the user explicitly wants one model pinned for both
generation and editing.

Codex does not expose session-only `--profile` or `--config/-c` overrides to
this local MCP. Never claim those overrides are reflected here. Before sending
sensitive input when such overrides may be active, call
`get_image_capabilities` and confirm the reported provider with the user.
