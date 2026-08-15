from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from finerouter_imagegen.client import ImageData, ImageResponse
from finerouter_imagegen.outputs import build_output_paths, save_response


def response() -> ImageResponse:
    return ImageResponse(
        images=[ImageData(data=b"png", mime_type="image/png", extension="png")],
        model="gpt-image-2",
    )


class OutputTests(unittest.TestCase):
    def test_multiple_output_names(self) -> None:
        paths = build_output_paths(
            count=2,
            output_format="png",
            out="output/cat.jpg",
        )
        self.assertEqual([path.name for path in paths], ["cat-1.png", "cat-2.png"])

    def test_out_dir_uses_stable_image_names(self) -> None:
        paths = build_output_paths(
            count=2,
            output_format="webp",
            out_dir="output",
        )
        self.assertEqual([path.name for path in paths], ["image_1.webp", "image_2.webp"])

    def test_error_and_version_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "cat.png"
            first = save_response(response(), [target], conflict="error")
            self.assertEqual(first[0].read_bytes(), b"png")
            with self.assertRaises(FileExistsError):
                save_response(response(), [target], conflict="error")
            second = save_response(response(), [target], conflict="version")
            self.assertEqual(second[0].name, "cat-v2.png")

    def test_overwrite_replaces_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "cat.png"
            target.write_bytes(b"old")
            save_response(response(), [target], conflict="overwrite")
            self.assertEqual(target.read_bytes(), b"png")

    def test_partial_write_never_publishes_a_corrupt_output(self) -> None:
        class PartialWriter:
            def __init__(self, handle: object) -> None:
                self.handle = handle

            def __enter__(self) -> "PartialWriter":
                self.handle.__enter__()  # type: ignore[attr-defined]
                return self

            def __exit__(self, *args: object) -> object:
                return self.handle.__exit__(*args)  # type: ignore[attr-defined]

            def write(self, data: bytes) -> None:
                self.handle.write(data[:2])  # type: ignore[attr-defined]
                raise OSError("simulated disk write failure")

        original_open = Path.open

        def failing_open(path: Path, *args: object, **kwargs: object) -> object:
            handle = original_open(path, *args, **kwargs)
            return PartialWriter(handle) if ".tmp-" in path.name else handle

        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "cat.png"
            with mock.patch.object(Path, "open", failing_open):
                with self.assertRaisesRegex(OSError, "simulated"):
                    save_response(response(), [target], conflict="error")
            self.assertFalse(target.exists())
            self.assertEqual(list(target.parent.glob(".*.tmp-*")), [])

            target.write_bytes(b"old")
            with mock.patch.object(Path, "open", failing_open):
                with self.assertRaisesRegex(OSError, "simulated"):
                    save_response(response(), [target], conflict="overwrite")
            self.assertEqual(target.read_bytes(), b"old")


if __name__ == "__main__":
    unittest.main()
