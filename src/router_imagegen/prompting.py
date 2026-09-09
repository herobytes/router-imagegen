"""Structured prompt helpers for explicit prompt-augmentation requests."""

from __future__ import annotations

from collections.abc import Mapping


PROMPT_FIELDS = (
    "use_case",
    "asset_type",
    "input_images",
    "scene",
    "subject",
    "style",
    "composition",
    "lighting",
    "palette",
    "materials",
    "text",
    "constraints",
    "negative",
)

LABELS = {
    "use_case": "Use case",
    "asset_type": "Asset type",
    "input_images": "Input images",
    "scene": "Scene/backdrop",
    "subject": "Subject",
    "style": "Style/medium",
    "composition": "Composition/framing",
    "lighting": "Lighting/mood",
    "palette": "Color palette",
    "materials": "Materials/textures",
    "text": "Text (verbatim)",
    "constraints": "Constraints",
    "negative": "Avoid",
}


def augment_prompt(
    prompt: str,
    fields: Mapping[str, object] | None = None,
    *,
    enabled: bool = False,
) -> str:
    prompt = prompt.strip()
    if not prompt:
        raise ValueError("prompt must not be empty")
    if not enabled:
        return prompt

    values = fields or {}
    lines: list[str] = []
    if values.get("use_case"):
        lines.append(f"Use case: {values['use_case']}")
    if values.get("asset_type"):
        lines.append(f"Asset type: {values['asset_type']}")
    lines.append(f"Primary request: {prompt}")
    for field in PROMPT_FIELDS[2:]:
        value = values.get(field)
        if value is None or str(value).strip() == "":
            continue
        rendered = str(value).strip()
        if field == "text":
            rendered = f'"{rendered}"'
        lines.append(f"{LABELS[field]}: {rendered}")
    return "\n".join(lines)
