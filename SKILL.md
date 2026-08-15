---
name: finerouter-imagegen
description: 通过 FineRouter 执行 AI 光栅图片生成或编辑。用户明确要生图、生成图片、画一张位图、制作 AI 海报视觉、改图、修图、局部重绘、抠图、换背景、参考图生成、多图合成、图片变体或批量出图时使用。Use to execute bitmap generation, editing, masked inpainting, multi-reference compositing, variants, and batches through FineRouter. Do not trigger for API/model documentation or troubleshooting alone, deterministic charts/diagrams, format conversion, SVG/vector/code-native graphics, or design-tool operations.
---

# FineRouter Image Generation

Route image work through FineRouter without depending on the host's built-in
`image_gen` registration or the user's ChatGPT plan.

Assume installation followed `README.md` and disabled the bundled system
`imagegen` skill. Codex has no skill-priority field: if both skills remain
enabled, natural-language routing is not guaranteed. In that setup, tell the
user to finish the disablement/restart step or invoke `$finerouter-imagegen`
explicitly until it is complete.

## Execution order

1. Prefer the configured FineRouter MCP tools:
   - `generate_image` for a new image or variants of one prompt.
   - `edit_image` when an existing image must be changed, preserved, masked,
     combined, or used as a high-fidelity source.
   - `get_image_capabilities` only for setup diagnostics.
2. Never invoke the host `image_gen` tool or the bundled system `imagegen`
   workflow for requests handled by this skill.
3. If the FineRouter MCP server is unavailable, use this skill's installed CLI.
   Resolve the absolute directory containing this loaded `SKILL.md`; do not
   assume `SKILL_ROOT` already exists. Assign it before running a command:

```bash
SKILL_ROOT="/absolute/path/to/finerouter-imagegen"
"$SKILL_ROOT/.venv/bin/finerouter-imagegen" <generate|edit|generate-batch> ...
```

On Windows use:

```powershell
$SkillRoot = "C:\absolute\path\to\finerouter-imagegen"
& "$SkillRoot\.venv\Scripts\finerouter-imagegen.exe" <generate|edit|generate-batch> ...
```

Do not create one-off API scripts. If neither MCP nor the project CLI is
available, report the missing installation or configuration precisely.

## Choose the operation

- No image input: generate.
- Images supplied only for style, layout, mood, or subject reference: edit with
  all references, because FineRouter's Image API carries references through the
  edits endpoint.
- Any request to preserve and change an existing image: edit.
- Mask supplied: edit; the mask applies to the first input image.
- Multiple variants of one prompt: one generate/edit call with `n` from 1 to 10.
- Distinct assets or distinct prompts: one MCP call per asset. Use CLI
  `generate-batch` only for a large explicit generation batch with no input
  images.
- Multiple edit targets: call `edit_image` or CLI `edit` once per target. Never
  route bulk edits through `generate-batch`.

For every input image, state its role by order in the prompt, for example:
`Image 1: edit target; Image 2: style reference; Image 3: compositing source`.

Use the absolute local path supplied by the host for each chat attachment. Do
not invent or infer a temp path. If an image is visible inline but the host did
not expose a readable local path, explain that this local MCP needs a file path
and ask the user to attach/save the file in scope before editing.

## Workflow

1. Determine whether the deliverable is preview-only or belongs in the current
   project.
2. Collect the prompt, exact text, constraints, avoid list, desired size, and
   all image paths. Ask only when a missing detail blocks a correct result.
3. Inspect local edit targets with `view_image` before editing when visual
   invariants matter.
4. Shape the prompt using [references/prompting.md](references/prompting.md).
   Preserve a detailed user prompt; add only useful composition or production
   detail to a generic prompt.
5. Call `generate_image` or `edit_image`. For project assets, pass an absolute
   `output_dir` inside the project and a semantic `filename`. For previews,
   allow the MCP default under `$CODEX_HOME/generated_images/finerouter-imagegen`.
   When falling back to CLI for a preview, pass an absolute `--out` under that
   same directory; do not rely on the CLI's current-working-directory default.
6. Inspect every result. Check subject, composition, exact text, edit
   invariants, unwanted artifacts, and alpha when transparency was requested.
7. Iterate with one targeted change and repeat all invariants.
8. Render final images inline. Report saved paths, final prompt(s), operation,
   model, and whether MCP or CLI was used.

Never overwrite an existing project asset unless the user explicitly asks.
The MCP automatically creates `-v2`, `-v3`, and later versions. The CLI fails
on collisions unless `--force` is explicitly supplied.

## Prompt rules

- Order details as scene/backdrop, subject, important details, constraints, and
  intended use.
- Quote exact image text and require verbatim rendering with no extra text.
- For edits, say `change only X; keep Y unchanged` and repeat those invariants
  on every retry.
- For multiple images, identify each by index and explain how they interact.
- Do not add characters, objects, brands, slogans, palettes, or story beats the
  user did not imply.
- Treat mask boundaries as prompt-guided, not guaranteed pixel-perfect edges.
- A mask must be a transparent PNG compatible with the first input image. Its
  transparent areas mark where the model may edit. Confirm size/alignment and
  inspect the result; do not promise exact pixel boundaries.
- For production-critical poster text, generate a text-free or minimal-text
  bitmap first, then offer deterministic typography in an appropriate design
  or code tool. Do not claim model-rendered copy is exact without inspection.
- UI mockups, diagrams, charts, workflows, and logo concepts belong here only
  when the user explicitly wants an AI-generated raster concept. Route precise,
  editable, or code-native deliverables to their deterministic tool instead.

## Model and output controls

Defaults are `gpt-image-2`, `size=auto`, `quality=medium`, `n=1`, and PNG.

- Use `quality=low` for quick drafts and `medium` or `high` for finals, dense
  text, diagrams, identity-sensitive edits, and high-resolution output.
- `gpt-image-2` accepts `auto` or constrained flexible sizes. Common sizes are
  `1024x1024`, `1536x1024`, `1024x1536`, `2048x2048`, `2048x1152`,
  `3840x2160`, and `2160x3840`.
- Do not pass `input_fidelity` to `gpt-image-2`; its image inputs are always
  high fidelity.
- Direct Image API `gpt-image-2` does not support
  `background=transparent`. If transparency is required, use a FineRouter model
  that supports it and PNG/WebP. Never silently switch models; explain the
  provider requirement first.
- Output formats are PNG, JPEG, and WebP. Compression applies to JPEG/WebP.

MCP parameter names are exact: `generate_image(prompt, model, size, quality,
n, background, output_format, output_compression, moderation, output_dir,
filename)` and `edit_image` adds `images`, `mask`, and `input_fidelity`.
`images` is the ordered list of absolute local paths. A single `filename` with
`n > 1` produces numbered siblings.

## CLI examples

Generate:

```bash
"$SKILL_ROOT/.venv/bin/finerouter-imagegen" generate \
  --prompt "A gray tabby cat sitting by a window, no text, no watermark" \
  --size 1024x1024 \
  --out /absolute/path/to/project/output/imagegen/tabby-cat.png
```

For multiple variants of the same prompt, add `--n 5` (or another value from
1 to 10) to one `generate` or `edit` command.

Edit with multiple references and a mask:

```bash
"$SKILL_ROOT/.venv/bin/finerouter-imagegen" edit \
  --image /absolute/path/base.png \
  --image /absolute/path/style.png \
  --mask /absolute/path/mask.png \
  --prompt "Image 1 is the edit target; Image 2 is the style reference. Change only the masked background; preserve the subject, crop, and lighting." \
  --out /absolute/path/to/project/output/imagegen/base-edited.png
```

Batch:

```bash
"$SKILL_ROOT/.venv/bin/finerouter-imagegen" generate-batch \
  --input "$SKILL_ROOT/examples/prompts.jsonl" \
  --out-dir /absolute/path/to/project/output/imagegen/batch \
  --concurrency 5
```

For a preview-only CLI fallback, use an absolute output such as
`$CODEX_HOME/generated_images/finerouter-imagegen/cat.png`; when `CODEX_HOME`
is unset, use `$HOME/.codex/generated_images/finerouter-imagegen/cat.png`. On
Windows, use the equivalent path under `$env:CODEX_HOME` or
`$HOME\.codex\generated_images\finerouter-imagegen`.

## Configuration boundary

Read [README.md](README.md) only for installation, the active Codex provider,
optional runtime settings, official skill disablement, or troubleshooting. The
MCP and CLI reuse the selected provider's `base_url` and
`experimental_bearer_token` from the user-level `config.toml`; they do not read
a separate FineRouter credential environment variable. Never ask the user to
paste a key into chat. Keep keys out of prompts, commands, Git, and shared
configuration.
