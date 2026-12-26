"""Standalone industrial color-grade stage (independent of full video assembly).

Usage:
  python grade_materials.py --input processed --count 10 --output output/graded_materials_demo
  python grade_materials.py --input path/to/clips --all --profile industrial_main_indoor
"""
from __future__ import annotations

import argparse
import json
import random
import secrets
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from post_look import (
    apply_preview_look,
    default_profile_id,
    load_profiles,
    resolve_dynamic_look,
    resolve_profile,
    write_look_compare_sheet,
    write_look_handoff,
)

ROOT = Path(__file__).resolve().parent
VIDEO_EXTS = {".mp4", ".mov", ".MP4", ".MOV", ".m4v"}


def list_videos(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix in VIDEO_EXTS and "graded" not in path.parts
    )


def extract_frame(video: Path, output: Path, *, at_ratio: float = 0.4) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    # mid-ish frame
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(video)],
        capture_output=True,
        text=True,
        check=False,
    )
    duration = 3.0
    try:
        duration = float(json.loads(probe.stdout)["format"]["duration"])
    except Exception:
        pass
    ss = max(0.1, min(duration * at_ratio, max(0.1, duration - 0.15)))
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{ss:.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            "-update",
            "1",
            str(output),
        ],
        check=True,
    )
    return output


def grade_one(
    source: Path,
    out_dir: Path,
    profile_id: str | None,
    catalog: dict[str, Any],
    *,
    index: int,
    dynamic: bool = True,
    tier: str = "main",
    strength: str | None = None,
) -> dict[str, Any]:
    stem = f"{index:02d}_{source.stem}"
    item_dir = out_dir / stem
    item_dir.mkdir(parents=True, exist_ok=True)
    graded = item_dir / f"{source.stem}_graded.mp4"
    raw_frame = item_dir / "frame_raw.jpg"
    graded_frame = item_dir / "frame_graded.jpg"
    compare = item_dir / "compare_raw_vs_graded.jpg"

    original_link = item_dir / f"{source.stem}_original{source.suffix.lower()}"
    if not original_link.exists():
        try:
            original_link.hardlink_to(source)
        except OSError:
            shutil.copy2(source, original_link)

    # Dynamic path: analyze clip, pick indoor/outdoor, adapt for exposure, then strength.
    decision = resolve_dynamic_look(
        source,
        catalog,
        tier=tier,
        force_profile_id=None if dynamic else profile_id,
        dynamic=dynamic,
        strength=strength,
    )
    apply_preview_look(source, graded, look_decision=decision)
    extract_frame(source, raw_frame)
    extract_frame(graded, graded_frame)
    resolved_id = str(decision["profile_id"])
    strength_key = str(decision.get("look_strength") or "standard")
    write_look_compare_sheet(raw_frame, graded_frame, compare, f"{resolved_id}/{strength_key}")
    write_look_handoff(item_dir / "looks", catalog, resolved_id, decision["profile"], decision=decision)

    analysis = decision.get("analysis") or {}
    return {
        "index": index,
        "source": str(source.resolve()),
        "original_copy": str(original_link.resolve()),
        "graded_video": str(graded.resolve()),
        "frame_raw": str(raw_frame.resolve()),
        "frame_graded": str(graded_frame.resolve()),
        "compare": str(compare.resolve()),
        "profile_id": resolved_id,
        "look_strength": strength_key,
        "ffmpeg_vf": decision.get("ffmpeg_vf"),
        "scene_class": analysis.get("scene_class"),
        "exposure_class": analysis.get("exposure_class"),
        "y_mean": analysis.get("y_mean"),
        "highlight_ratio": analysis.get("highlight_ratio"),
        "shadow_ratio": analysis.get("shadow_ratio"),
        "adapt_notes": decision.get("adapt_notes"),
        "dynamic": dynamic,
    }


def grade_batch(
    input_dir: Path,
    output_dir: Path,
    *,
    count: int = 10,
    profile_id: str | None = None,
    seed: int | None = None,
    grade_all: bool = False,
    strength: str | None = None,
) -> dict[str, Any]:
    catalog = load_profiles()
    default_id = profile_id or default_profile_id(catalog, tier="main")
    videos = list_videos(input_dir)
    if not videos:
        raise FileNotFoundError(f"no videos under {input_dir}")

    rng = random.Random(seed if seed is not None else secrets.randbelow(2_000_000_000))
    if grade_all or count >= len(videos):
        selected = list(videos)
    else:
        selected = rng.sample(videos, k=count)

    output_dir.mkdir(parents=True, exist_ok=True)
    write_look_handoff(
        output_dir / "looks",
        catalog,
        default_id,
        resolve_profile(catalog, default_id),
        decision={
            "analysis": {"scene_class": "per_clip", "exposure_class": "per_clip"},
            "adapt_notes": ["dynamic_per_clip_see_item_looks"],
            "ffmpeg_vf": "per_clip",
            "look_strength": strength or catalog.get("defaults", {}).get("look_strength_main", "punch"),
        },
    )

    # --profile forces baseline id only when dynamic=False; default is full dynamic.
    force_id = profile_id  # if user passes --profile, still allow as scene prior override base
    items: list[dict[str, Any]] = []
    for index, source in enumerate(selected, start=1):
        items.append(
            grade_one(
                source,
                output_dir,
                force_id,
                catalog,
                index=index,
                dynamic=True,
                tier="main",
                strength=strength,
            )
        )
    # Contact sheet of all compares if few enough
    contact = output_dir / "contact_sheet_all_compares.jpg"
    try:
        from PIL import Image

        thumbs = []
        for item in items:
            with Image.open(item["compare"]) as im:
                thumbs.append(im.convert("RGB").resize((540, 510)))
        if thumbs:
            cols = min(5, len(thumbs))
            rows = (len(thumbs) + cols - 1) // cols
            sheet = Image.new("RGB", (cols * 540, rows * 510), "#111111")
            for i, thumb in enumerate(thumbs):
                sheet.paste(thumb, ((i % cols) * 540, (i // cols) * 510))
            sheet.save(contact, quality=90)
    except Exception:
        contact = None

    manifest = {
        "stage": "post_look_only",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "input_dir": str(input_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
        "profile_id": "dynamic_per_clip",
        "profile_default_baseline": default_id,
        "look_strength": strength or catalog.get("defaults", {}).get("look_strength_main", "punch"),
        "profile_label": "SOP dynamic indoor/outdoor + exposure + strength",
        "selection_seed": seed,
        "count_requested": count,
        "count_graded": len(items),
        "items": items,
        "contact_sheet": str(contact.resolve()) if contact and Path(contact).is_file() else None,
        "handoff": str((output_dir / "looks" / "PROFILE.md").resolve()),
        "note": "Independent grade stage. Originals preserved; graded MP4 for pool or review. Default strength=punch (v3).",
    }
    manifest_path = output_dir / "grade_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Standalone industrial color grade for raw materials")
    parser.add_argument("--input", type=Path, default=ROOT / "processed", help="Material root (recursive *.mp4)")
    parser.add_argument("--output", type=Path, default=None, help="Output directory")
    parser.add_argument("--count", type=int, default=10, help="Random sample size")
    parser.add_argument("--all", action="store_true", help="Grade every clip under input")
    parser.add_argument("--profile", type=str, default=None, help="post_look profile id")
    parser.add_argument(
        "--strength",
        type=str,
        default=None,
        choices=["subtle", "standard", "punch"],
        help="look strength (default: punch for main account)",
    )
    parser.add_argument("--seed", type=int, default=None, help="Sample seed")
    args = parser.parse_args()
    output = args.output or (ROOT / "output" / "graded_materials" / datetime.now().strftime("grade_%Y%m%d_%H%M%S"))
    manifest = grade_batch(
        args.input,
        output,
        count=max(1, args.count),
        profile_id=args.profile,
        seed=args.seed,
        grade_all=bool(args.all),
        strength=args.strength,
    )
    print(
        json.dumps(
            {
                "ok": True,
                "output_dir": manifest["output_dir"],
                "count": manifest["count_graded"],
                "profile": manifest["profile_id"],
                "look_strength": manifest.get("look_strength"),
            },
            ensure_ascii=False,
        )
    )
    print("manifest:", manifest["output_dir"] + "/grade_manifest.json")
    if manifest.get("contact_sheet"):
        print("contact:", manifest["contact_sheet"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
