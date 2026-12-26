"""Extract repeatable color-region measurements from reference layout images."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[3]
SOURCE = (
    ROOT
    / "governance"
    / "consulting_and_requirements"
    / "attachments_and_extractions"
    / ".tmp_0711_embedded_assets_20260720"
)
OUT = ROOT / "governance" / "standards" / "measurements" / "image7_15_color_regions.json"


def bbox_for(pixels: list[tuple[int, int]], width: int, height: int) -> dict[str, int] | None:
    if not pixels:
        return None
    xs = [point[0] for point in pixels]
    ys = [point[1] for point in pixels]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs) + 1, max(ys) + 1
    return {
        "x": x0,
        "y": y0,
        "w": x1 - x0,
        "h": y1 - y0,
        "x_1080": round(x0 * 1080 / width),
        "y_1920": round(y0 * 1920 / height),
        "w_1080": round((x1 - x0) * 1080 / width),
        "h_1920": round((y1 - y0) * 1920 / height),
    }


def horizontal_runs(mask: list[list[bool]], width: int, height: int) -> list[dict[str, int]]:
    active = [sum(row) >= max(10, width // 80) for row in mask]
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for y, enabled in enumerate(active + [False]):
        if enabled and start is None:
            start = y
        elif not enabled and start is not None:
            if y - start >= 3:
                runs.append((start, y))
            start = None
    return [
        {
            "y": start,
            "h": end - start,
            "y_1920": round(start * 1920 / height),
            "h_1920": round((end - start) * 1920 / height),
        }
        for start, end in runs
    ]


def classify(r: int, g: int, b: int) -> dict[str, bool]:
    return {
        "non_black": max(r, g, b) > 40,
        "white": min(r, g, b) > 170 and max(r, g, b) - min(r, g, b) < 70,
        "yellow": r > 160 and g > 125 and b < 110,
        "red": r > 145 and g < 115 and b < 125,
        "blue": b > 105 and r < 150 and g < 175,
        "cyan": g > 135 and b > 130 and r < 100,
        "gray": abs(r - g) < 20 and abs(g - b) < 20 and 55 < r < 200,
    }


def measure(path: Path) -> dict[str, object]:
    image = Image.open(path).convert("RGB")
    width, height = image.size
    buckets: dict[str, list[tuple[int, int]]] = {key: [] for key in classify(0, 0, 0)}
    masks: dict[str, list[list[bool]]] = {key: [[False] * width for _ in range(height)] for key in buckets}
    for y in range(height):
        for x in range(width):
            flags = classify(*image.getpixel((x, y)))
            for name, enabled in flags.items():
                if enabled:
                    buckets[name].append((x, y))
                    masks[name][y][x] = True
    return {
        "source_size": {"w": width, "h": height},
        "regions": {
            name: {"bbox": bbox_for(points, width, height), "row_runs": horizontal_runs(masks[name], width, height)}
            for name, points in buckets.items()
        },
    }


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {path.stem: measure(path) for path in sorted(SOURCE.glob("image*.png")) if 7 <= int(path.stem[5:]) <= 15}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
