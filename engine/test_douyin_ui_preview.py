from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from douyin_ui_preview import REFERENCE, compose_douyin_ui_preview


def main() -> int:
    if not REFERENCE.is_file():
        raise AssertionError("Douyin UI reference is unavailable")
    with TemporaryDirectory() as directory:
        source = Path(directory) / "frame.png"
        output = Path(directory) / "preview.png"
        Image.new("RGB", (1080, 1920), "#2f4e60").save(source)
        compose_douyin_ui_preview(source, output)
        image = Image.open(output).convert("RGB")
        if image.getpixel((540, 1850)) == (47, 78, 96):
            raise AssertionError("bottom Douyin comment panel was not composited")
        if image.getpixel((990, 850)) == (47, 78, 96):
            raise AssertionError("right-side playback UI was not composited")
    print("douyin_ui_preview: playback UI composite checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
