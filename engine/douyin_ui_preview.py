"""Composite the supplied Douyin playback UI onto a rendered review frame."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parent
REFERENCE = ROOT.parents[1] / "source_assets" / "material" / "screenshot-for-getting-font" / "iPhone_sc_actual.jpg"


def compose_douyin_ui_preview(frame_path: str | Path, out_path: str | Path, reference_path: str | Path = REFERENCE) -> Path:
    frame = Image.open(frame_path).convert("RGBA")
    reference = Image.open(reference_path).convert("RGBA").resize(frame.size, Image.Resampling.LANCZOS)
    width, height = frame.size
    pixels = reference.load()
    mask = Image.new("L", frame.size, 0)
    alpha = mask.load()

    # The bottom input panel is an opaque platform control. Above it, retain
    # only actual UI glyphs and the two circular avatars, never the reference
    # video's pixels or its red measurement lines.
    bottom_bar_y = round(height * 842 / 930)
    lower_text_top = round(height * 744 / 930)
    rail_left = round(width * 372 / 433)
    rail_top = round(height * 385 / 930)
    rail_bottom = round(height * 738 / 930)
    for y in range(height):
        for x in range(width):
            red, green, blue, _ = pixels[x, y]
            if y >= bottom_bar_y:
                alpha[x, y] = 255
                continue
            bright_glyph = min(red, green, blue) >= 185
            if lower_text_top < y < bottom_bar_y and bright_glyph:
                alpha[x, y] = 255
            elif rail_left < x and rail_top < y < rail_bottom and bright_glyph:
                alpha[x, y] = 255

    draw = ImageDraw.Draw(mask)
    scale_x, scale_y = width / 433, height / 930
    for cx, cy, radius in ((397, 414, 25), (397, 444, 21), (397, 806, 25)):
        draw.ellipse(
            (
                round((cx - radius) * scale_x),
                round((cy - radius) * scale_y),
                round((cx + radius) * scale_x),
                round((cy + radius) * scale_y),
            ),
            fill=255,
        )

    reference.putalpha(mask)
    frame.alpha_composite(reference)
    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    frame.convert("RGB").save(output)
    return output
