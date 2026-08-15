from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from router_imagegen.prompting import augment_prompt
from router_imagegen.validation import (
    normalize_output_format,
    validate_input_images,
    validate_request_options,
    validate_size,
)


class ValidationTests(unittest.TestCase):
    def test_normalizes_jpg(self) -> None:
        self.assertEqual(normalize_output_format("jpg"), "jpeg")

    def test_accepts_valid_gpt_image_2_sizes(self) -> None:
        for size in ("auto", "1024x1024", "2048x1152", "3840x2160"):
            with self.subTest(size=size):
                validate_size(size, "gpt-image-2")

    def test_rejects_non_multiple_of_16(self) -> None:
        with self.assertRaisesRegex(ValueError, "multiples of 16"):
            validate_size("1025x1024", "gpt-image-2")

    def test_rejects_gpt_image_2_transparency(self) -> None:
        with self.assertRaisesRegex(ValueError, "does not support"):
            validate_request_options(
                model="gpt-image-2",
                n=1,
                size="1024x1024",
                quality="medium",
                background="transparent",
                output_format="png",
                output_compression=None,
                moderation=None,
            )

    def test_snapshot_model_uses_gpt_image_2_rules(self) -> None:
        snapshot = "gpt-image-2-2026-04-21"
        validate_size("2048x1152", snapshot)
        with self.assertRaisesRegex(ValueError, "does not support"):
            validate_request_options(
                model=snapshot,
                n=1,
                size="1024x1024",
                quality="medium",
                background="transparent",
                output_format="png",
                output_compression=None,
                moderation=None,
            )

    def test_rejects_non_integer_variant_count_cleanly(self) -> None:
        with self.assertRaisesRegex(ValueError, "n must be an integer"):
            validate_request_options(
                model="gpt-image-2",
                n="two",  # type: ignore[arg-type]
                size="1024x1024",
                quality="medium",
                background=None,
                output_format="png",
                output_compression=None,
                moderation=None,
            )

    def test_accepts_transparency_on_compatible_model(self) -> None:
        validate_request_options(
            model="gpt-image-1.5",
            n=1,
            size="1024x1024",
            quality="high",
            background="transparent",
            output_format="webp",
            output_compression=90,
            moderation="auto",
            input_fidelity="high",
        )

    def test_accepts_provider_specific_model_and_size(self) -> None:
        validate_request_options(
            model="flux-1.1-pro",
            n=1,
            size="1280x720",
            quality="medium",
            background=None,
            output_format="png",
            output_compression=None,
            moderation=None,
        )

    def test_rejects_output_compression_for_png(self) -> None:
        with self.assertRaisesRegex(ValueError, "only supported for jpeg or webp"):
            validate_request_options(
                model="gpt-image-2",
                n=1,
                size="1024x1024",
                quality="medium",
                background=None,
                output_format="png",
                output_compression=80,
                moderation=None,
            )

    def test_validates_input_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / "input.png"
            Image.new("RGB", (32, 32), "red").save(image)
            self.assertEqual(validate_input_images([image]), [image])
            with self.assertRaisesRegex(ValueError, "does not exist"):
                validate_input_images([Path(temporary) / "missing.png"])

            text = Path(temporary) / "private.txt"
            text.write_text("private material", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "not a valid"):
                validate_input_images([text])

            link = Path(temporary) / "linked.png"
            try:
                link.symlink_to(image)
            except OSError:
                pass
            else:
                with self.assertRaisesRegex(ValueError, "symbolic link"):
                    validate_input_images([link])

    def test_validates_mask_alpha_dimensions_and_format(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            first = Path(temporary) / "first.png"
            mask = Path(temporary) / "mask.png"
            Image.new("RGBA", (32, 32), (255, 0, 0, 255)).save(first)
            Image.new("RGBA", (32, 32), (255, 255, 255, 0)).save(mask)
            self.assertEqual(validate_input_images([first], mask), [first])

            jpeg = Path(temporary) / "first.jpg"
            Image.new("RGB", (32, 32), "red").save(jpeg)
            self.assertEqual(validate_input_images([jpeg], mask), [jpeg])

            Image.new("RGB", (32, 32), "white").save(mask)
            with self.assertRaisesRegex(ValueError, "alpha channel"):
                validate_input_images([first], mask)

            Image.new("RGBA", (16, 32), (255, 255, 255, 0)).save(mask)
            with self.assertRaisesRegex(ValueError, "identical dimensions"):
                validate_input_images([first], mask)


class PromptingTests(unittest.TestCase):
    def test_structures_selected_fields(self) -> None:
        prompt = augment_prompt(
            "a cat",
            {
                "use_case": "photorealistic-natural",
                "lighting": "soft window light",
                "text": "CAT",
            },
        )
        self.assertEqual(
            prompt,
            "Use case: photorealistic-natural\n"
            "Primary request: a cat\n"
            "Lighting/mood: soft window light\n"
            'Text (verbatim): "CAT"',
        )

    def test_no_augmentation_returns_original(self) -> None:
        self.assertEqual(augment_prompt("  a cat  ", enabled=False), "a cat")


if __name__ == "__main__":
    unittest.main()
