# Prompting Reference

Use this reference only when the user explicitly asks to optimize, rewrite,
expand, or translate a prompt, or explicitly supplies structured CLI prompt
fields. Never apply it silently to an ordinary generation or edit request.

Before sending a revised prompt, show or report the exact wording. Do not infer
new requirements, image roles, constraints, negative terms, or stylistic detail.

## Contents

- [Shared schema](#shared-schema)
- [Specificity](#specificity)
- [Input image roles](#input-image-roles)
- [Edit invariants](#edit-invariants)
- [Text](#text)
- [Use-case taxonomy](#use-case-taxonomy)
- [Recipes](#recipes)

## Shared schema

Use only fields the user explicitly supplied or approved:

```text
Use case: <taxonomy slug>
Asset type: <where the image will be used>
Primary request: <the user's request>
Input images: <Image 1: role; Image 2: role>
Scene/backdrop: <environment>
Subject: <main subject>
Style/medium: <photo, illustration, 3D, etc.>
Composition/framing: <viewpoint, crop, placement, negative space>
Lighting/mood: <light source and atmosphere>
Color palette: <only when relevant>
Materials/textures: <surface details>
Text (verbatim): "<exact text>"
Constraints: <must keep and must include>
Avoid: <must not include>
```

## Specificity

- Preserve the base prompt verbatim inside `Primary request`.
- Do not add specificity to a generic prompt unless the user asks for it and
  approves the proposed direction.
- Do not invent characters, props, brands, slogans, palettes, or plot.
- Use real camera, material, lighting, and texture language for photorealism.
- Mention negative space only when later UI or copy actually needs it.

## Input image roles

Do not assume every image is an edit target. Use roles supplied or confirmed by
the user, identifying each input by order:

```text
Image 1: base image and edit target.
Image 2: style reference only.
Image 3: product to composite into Image 1.
```

Explain placement, scale, perspective, lighting, and which input controls the
final crop. The edit workflow accepts up to sixteen inputs.

## Edit invariants

When the user asks for prompt rewriting, preserve their requested change and
only add invariants they explicitly supplied or approved:

```text
Change only the background to a rainy evening street. Preserve the person's
identity, face, pose, clothing, crop, camera angle, foreground objects, and all
other pixels as closely as possible. Add no text or logos.
```

Do not change retry wording without explicit user approval.

## Text

- Quote exact text and preserve capitalization.
- Specify font category, weight, color, size, alignment, and placement.
- Require no extra text.
- Spell uncommon words letter by letter when needed.
- Use medium or high quality for labels, diagrams, posters, or dense copy.
- Review every word; image models can still drift on production typography.

## Use-case taxonomy

Generate:

- `photorealistic-natural`: candid or editorial photography with real texture.
- `product-mockup`: product, packaging, catalog, or merchandise imagery.
- `ui-mockup`: practical application or website mockups at stated fidelity.
- `infographic-diagram`: structured diagrams and information graphics.
- `scientific-educational`: accurate learning visuals with required labels.
- `ads-marketing`: campaign creative with audience, positioning, and exact copy.
- `productivity-visual`: slides, charts, workflows, and business visuals.
- `logo-brand`: simple mark exploration with a strong silhouette.
- `illustration-story`: narrative art, comics, and children's illustration.
- `stylized-concept`: 3D, clay, painterly, or style-led concept art.
- `historical-scene`: period-accurate environments, clothing, and objects.

Edit:

- `text-localization`: replace only text while preserving layout.
- `identity-preserve`: preserve face, body, pose, hair, and expression.
- `precise-object-edit`: remove or replace a named element only.
- `lighting-weather`: alter light, time, season, or atmosphere only.
- `background-extraction`: isolate a subject for transparent output.
- `style-transfer`: apply a visual treatment without extra elements.
- `compositing`: combine inputs with matching scale, perspective, and light.
- `sketch-to-render`: preserve sketch proportions, layout, and perspective.

## Recipes

Simple generation:

```text
Use case: photorealistic-natural
Asset type: square preview
Primary request: a gray tabby cat sitting beside a sunlit window
Style/medium: natural editorial photography with realistic fur texture
Composition/framing: eye-level medium shot
Lighting/mood: soft morning window light
Constraints: one cat only; no collar; no text; no watermark
```

Product edit:

```text
Use case: precise-object-edit
Asset type: product catalog image
Primary request: replace only the tabletop with pale gray stone
Input images: Image 1 is the edit target and defines product identity and crop
Constraints: preserve the product, label, edges, reflections, camera angle, and
lighting; change nothing else; no new text; no watermark
```

Multiple references:

```text
Use case: compositing
Primary request: place the product from Image 2 into the scene from Image 1
Input images: Image 1 defines the base scene and crop; Image 2 supplies the real
product; Image 3 supplies color and material style only
Composition/framing: keep Image 1 framing; center the product on the table
Constraints: preserve the product logo and proportions; match perspective,
contact shadow, reflections, and color temperature; no extra objects
```
