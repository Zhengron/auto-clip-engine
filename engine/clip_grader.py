"""clip_grader.py — 素材单片调色（调色对象=素材单片，非成片）。

工作流（修正版）：
  素材初筛（三档处置）→ 人工确认 → 【单片调色】→ 多帧预览（时间轴抽 3-5 帧整体判断）
  → 确认 → graded 素材入库 → 成片直接使用已调色素材（成片不再重复调色）。

核心能力：
- extract_clip_frames：时间轴均匀抽 N 帧（避开首尾 0.5s 黑场/淡入淡出段）。
- recommend_grade_profile：从抽帧亮度统计推荐档位（暗光/基线/强光），可人工覆盖。
- build_clip_grade_sheet：多帧并排联系表（每帧一行：原帧 | 调色帧，时间轴顺序）。
- apply_clip_grade：整段素材调色 → graded 素材（1080x1920@30 保音频）。
- grade_pool_status：graded 池与源池的对账（哪些已调色/未调色）。
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from color_grade import ColorGradeSpec, apply_color_grade, grade_spec_from_rules

GRADED_SUFFIX = "_graded"
DEFAULT_FRAME_COUNT = 4
FRAME_EDGE_MARGIN = 0.5        # 避开首尾 0.5s（黑场/淡入淡出）
GRADED_POOL_SUFFIX = "_graded" # 例：processed/customer_site_graded/
FONT_FILE = str(Path(__file__).resolve().parent / "font_hei.ttf")


class ClipGraderError(ValueError):
    pass


@dataclass(frozen=True)
class GradeRecommendation:
    profile_id: str                 # dark / base / bright
    mean_luminance: float
    adjusted_rules: dict[str, Any]  # 在客户档案规则之上叠加的档位调整


@dataclass
class ClipGradeSheet:
    clip: Path
    frame_count: int
    frame_times: list[float]
    sheet: Path                     # 联系表 JPG
    recommendation: GradeRecommendation | None

    def to_mapping(self) -> dict[str, Any]:
        return {
            "clip": str(self.clip),
            "frame_count": self.frame_count,
            "frame_times": self.frame_times,
            "sheet": str(self.sheet),
            "recommendation": {
                "profile_id": self.recommendation.profile_id,
                "mean_luminance": round(self.recommendation.mean_luminance, 1),
                "adjusted_rules": self.recommendation.adjusted_rules,
            } if self.recommendation else None,
        }


def _run(cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def _duration_seconds(path: str | Path) -> float:
    from material_intake import probe_media

    probe = probe_media(path)
    if probe.duration_seconds is None:
        raise ClipGraderError(f"无法读取素材时长: {path}")
    return probe.duration_seconds


def extract_clip_frames(
    clip: str | Path,
    out_dir: str | Path,
    *,
    frame_count: int = DEFAULT_FRAME_COUNT,
    ffmpeg: str = "ffmpeg",
) -> list[tuple[float, Path]]:
    """时间轴均匀抽 N 帧（避开首尾 0.5s），返回 [(时间点, PNG 路径)]。"""
    duration = _duration_seconds(clip)
    if frame_count < 1:
        raise ClipGraderError("frame_count 必须 ≥1")
    usable = max(0.0, duration - 2 * FRAME_EDGE_MARGIN)
    if usable <= 0:
        raise ClipGraderError(f"素材太短无法抽帧: {duration:.1f}s")
    times = [round(FRAME_EDGE_MARGIN + usable * index / (frame_count - 1), 3) for index in range(frame_count)]
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    frames: list[tuple[float, Path]] = []
    for index, at in enumerate(times):
        out = out_dir / f"frame_{index:02d}_{at:.1f}s.png"
        result = _run(
            [ffmpeg, "-v", "error", "-y", "-ss", str(at), "-i", str(clip),
             "-frames:v", "1", "-update", "1", str(out)]
        )
        if result.returncode != 0 or not out.is_file():
            raise ClipGraderError(f"抽帧失败 {clip.name} @{at}s: {result.stderr[:200]}")
        frames.append((at, out))
    return frames


def _apply_grade_to_image(input_png: Path, output_png: Path, spec: ColorGradeSpec, *, ffmpeg: str = "ffmpeg") -> Path:
    filters = spec.to_filter()
    command = [ffmpeg, "-v", "error", "-y", "-i", str(input_png)]
    if filters:
        command += ["-vf", filters]
    command += [str(output_png)]
    result = _run(command)
    if result.returncode != 0:
        raise ClipGraderError(f"调色抽帧失败: {result.stderr[:200]}")
    return output_png


def recommend_grade_profile(
    frames: Sequence[Path],
    base_rules: Mapping[str, Any],
) -> GradeRecommendation:
    """从抽帧亮度统计推荐档位（暗光/基线/强光），叠加到客户档案规则。"""
    import numpy as np
    from PIL import Image

    luminances: list[float] = []
    for frame in frames:
        with Image.open(frame) as image:
            gray = image.convert("L")
            luminances.append(float(sum(gray.getdata()) / (gray.width * gray.height)))
    mean = sum(luminances) / len(luminances) if luminances else 130.0
    merged: dict[str, Any] = {}
    if mean < 70:
        profile_id = "dark"
        merged = {"brightness": 12, "shadows": 25, "highlights": -5, "saturation": 4}
    elif mean > 180:
        profile_id = "bright"
        merged = {"brightness": 0, "highlights": -25, "shadows": 22, "saturation": 5}
    else:
        profile_id = "base"
    adjusted = {**base_rules, **merged}
    return GradeRecommendation(profile_id=profile_id, mean_luminance=mean, adjusted_rules=adjusted)


def build_clip_grade_sheet(
    clip: str | Path,
    out_dir: str | Path,
    rules: Mapping[str, Any],
    *,
    frame_count: int = DEFAULT_FRAME_COUNT,
    background_class: str | None = None,
    auto_recommend: bool = True,
    ffmpeg: str = "ffmpeg",
) -> ClipGradeSheet:
    """多帧并排联系表：每帧一行（原帧 | 调色帧），时间轴顺序，供整体判断单片调色效果。"""
    from PIL import Image

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = extract_clip_frames(clip, out_dir / "frames", frame_count=frame_count, ffmpeg=ffmpeg)
    recommendation = None
    effective_rules = dict(rules)
    if auto_recommend:
        recommendation = recommend_grade_profile([path for _, path in frames], rules)
        effective_rules = recommendation.adjusted_rules
    spec = grade_spec_from_rules(effective_rules, background_class=background_class)
    graded: list[Path] = []
    for index, (_, frame) in enumerate(frames):
        graded_path = out_dir / "frames" / f"graded_{index:02d}.png"
        _apply_grade_to_image(frame, graded_path, spec, ffmpeg=ffmpeg)
        graded.append(graded_path)
    # 拼联系表：每帧一行，左原右调 + 时间点标注 + 顶部标题
    from PIL import ImageDraw, ImageFont

    thumb_w, thumb_h = 300, 533
    gap = 8
    label_h = 28
    title_h = 40
    rows = len(frames)
    sheet = Image.new("RGB", (thumb_w * 2 + gap * 3, title_h + label_h + rows * (thumb_h + label_h) + gap), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(FONT_FILE, 22)
    profile_label = recommendation.profile_id if recommendation else "base"
    title = f"{Path(clip).name} | 档位:{profile_label} | 平均亮度:{int(recommendation.mean_luminance) if recommendation else '-'} | 每帧:左原帧→右调色"
    draw.text((gap, 6), title, fill=(255, 255, 255, 255), font=font)
    for index, ((at, frame), graded_path) in enumerate(zip(frames, graded)):
        y = title_h + label_h + index * (thumb_h + label_h) + 6
        with Image.open(frame) as left, Image.open(graded_path) as right:
            left = left.resize((thumb_w, thumb_h))
            right = right.resize((thumb_w, thumb_h))
        sheet.paste(left, (gap, y))
        sheet.paste(right, (gap * 2 + thumb_w, y))
        draw.text((gap, y - label_h + 12), f"t={at:.1f}s", fill=(255, 224, 0, 255), font=font)
    sheet_path = out_dir / "clip_grade_sheet.jpg"
    sheet.save(sheet_path, quality=88)
    return ClipGradeSheet(
        clip=Path(clip), frame_count=frame_count,
        frame_times=[at for at, _ in frames], sheet=sheet_path,
        recommendation=recommendation,
    )


def apply_clip_grade(
    clip: str | Path,
    output: str | Path,
    rules: Mapping[str, Any],
    *,
    background_class: str | None = None,
    ffmpeg: str = "ffmpeg",
) -> Path:
    """整段素材调色 → graded 素材（1080x1920@30 保音频）。"""
    return apply_color_grade(clip, output, rules, background_class=background_class, ffmpeg=ffmpeg)


def grade_pool(
    pool_dir: str | Path,
    *,
    rules: Mapping[str, Any],
    graded_dir: str | Path | None = None,
    background_class: str | None = None,
    limit: int | None = None,
    frame_count: int = DEFAULT_FRAME_COUNT,
    ffmpeg: str = "ffmpeg",
) -> dict[str, Any]:
    """对素材池逐片：抽帧 → 多帧联系表 → 整段调色 → graded 池。返回对账结果。"""
    pool = Path(pool_dir)
    if not pool.is_dir():
        raise ClipGraderError(f"素材池不存在: {pool}")
    if graded_dir is None:
        graded_dir = pool.parent / f"{pool.name}{GRADED_POOL_SUFFIX}"
    graded_dir = Path(graded_dir)
    graded_dir.mkdir(parents=True, exist_ok=True)
    report_dir = pool.parent / f"{pool.name}_grade_reports"
    report_dir.mkdir(parents=True, exist_ok=True)

    graded: list[dict[str, Any]] = []
    pending: list[str] = []
    for index, video in enumerate(sorted(pool.glob("*.mp4"))):
        if limit is not None and len(graded) >= limit:
            break
        graded_path = graded_dir / f"{video.stem}{GRADED_SUFFIX}.mp4"
        if graded_path.is_file() and graded_path.stat().st_size > 0:
            graded.append({"source": video.name, "graded": graded_path.name, "status": "already_graded"})
            continue
        try:
            sheet = build_clip_grade_sheet(
                video, report_dir / video.stem, rules,
                frame_count=frame_count, background_class=background_class, ffmpeg=ffmpeg,
            )
            apply_clip_grade(video, graded_path, rules, background_class=background_class, ffmpeg=ffmpeg)
            graded.append({
                "source": video.name,
                "graded": graded_path.name,
                "status": "graded",
                "sheet": str(sheet.sheet),
                "recommendation": sheet.recommendation.profile_id if sheet.recommendation else None,
                "frame_times": sheet.frame_times,
            })
        except ClipGraderError as exc:
            pending.append(f"{video.name}: {exc}")
    return {
        "pool": str(pool),
        "graded_dir": str(graded_dir),
        "graded_count": len([g for g in graded if g["status"] == "graded"]),
        "already_graded": len([g for g in graded if g["status"] == "already_graded"]),
        "pending_count": len(pending),
        "graded": graded,
        "pending": pending,
    }


def main(argv: list[str] | None = None) -> int:
    """python clip_grader.py --clip <素材.mp4> --rules <color_rules.json> [--frames 4] [--apply <out.mp4>]"""
    import argparse
    import json as _json

    parser = argparse.ArgumentParser(description="素材单片调色：多帧预览 + 整段调色")
    parser.add_argument("--clip", required=True, help="素材单片路径")
    parser.add_argument("--rules", help="color_rules JSON 文件（缺省用客户档案 demo_client）")
    parser.add_argument("--client", default="demo_client", help="客户档案 ID（取 color_rules）")
    parser.add_argument("--frames", type=int, default=DEFAULT_FRAME_COUNT)
    parser.add_argument("--apply", help="输出已调色素材路径（执行整段调色）")
    parser.add_argument("--out-dir", help="预览输出目录（缺省 clip 所在目录/_grade_preview）")
    parser.add_argument("--pool", help="素材池目录：逐片调色入库（--pool 模式）")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.rules:
        rules = _json.loads(Path(args.rules).read_text(encoding="utf-8"))
    else:
        from client_profile import load_profile

        rules = load_profile(args.client)["color_rules"]

    if args.pool:
        report = grade_pool(args.pool, rules=rules, limit=None)
        if args.json:
            print(_json.dumps(report, ensure_ascii=False, indent=1))
        else:
            print(f"[GRADE] 池 {report['pool']} → graded {report['graded_count']} / 已存在 {report['already_graded']} / 待处理 {report['pending_count']}")
        return 0

    out_dir = Path(args.out_dir) if args.out_dir else (Path(args.clip).parent / "_grade_preview")
    sheet = build_clip_grade_sheet(args.clip, out_dir, rules, frame_count=args.frames)
    if args.json:
        print(_json.dumps(sheet.to_mapping(), ensure_ascii=False, indent=1))
    else:
        print(f"[GRADE] 联系表: {sheet.sheet}")
        print(f"  档位推荐: {sheet.recommendation.profile_id if sheet.recommendation else 'base'}"
              f" (平均亮度 {sheet.recommendation.mean_luminance:.0f})" if sheet.recommendation else "  档位: base")
        print(f"  抽帧时间: {sheet.frame_times}")
    if args.apply:
        out = apply_clip_grade(args.clip, args.apply, rules)
        print(f"[GRADE] 已调色素材: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
