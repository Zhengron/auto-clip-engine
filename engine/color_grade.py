"""调色引擎（P1-2a）：把客户档案的 color_rules 编译为 FFmpeg 滤镜。

SOP §14 参数 → FFmpeg 映射（工业写实基线）：
  亮度 +8         -> eq=brightness=0.08
  对比度 +5       -> eq=contrast=1.05
  饱和度 +6       -> eq=saturation=1.06
  自然饱和度 +8   -> vibrance=intensity=0.08
  高光 -15        -> colorbalance=rh=-0.15:gh=-0.15:bh=-0.15
  阴影 +18        -> colorbalance=rs=0.18:gs=0.18:bs=0.18
  色温 -3~-6      -> colortemperature=temperature=7200（偏冷，保亮度）
  色调 0          -> 不生成 tint 滤镜

profile 的 color_rules.base / outdoor 是唯一真源；本模块只做翻译与执行。
剪映草稿的可编辑调色轨道是最终精修面（P1 后段接入）。
"""
from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

# 缺省 FFmpeg 亮度/对比度/饱和度的中性值（避免未声明字段产生意外偏移）
_NEUTRAL = {
    "brightness": 0.0,
    "contrast": 0.0,
    "saturation": 0.0,
    "vibrance": 0.0,
    "highlights": 0.0,
    "shadows": 0.0,
    "temperature_kelvin": 6500,
    "tint": 0.0,
}

SUPPORTED_KEYS = frozenset(_NEUTRAL)


@dataclass(frozen=True)
class ColorGradeSpec:
    """调色规格（SOP 百分比语义，编译时翻译为 FFmpeg 原生值）。

    brightness/contrast/saturation/vibrance/highlights/shadows 沿用 SOP 百分比标尺
    （+8 亮度 = +8%）；to_filter() 内换算：eq.brightness=x/100、eq.contrast=1+x/100、
    eq.saturation=1+x/100、vibrance=intensity=x/100、colorbalance=±x/100。
    """
    brightness: float = 0.0
    contrast: float = 0.0
    saturation: float = 0.0
    vibrance: float = 0.0
    highlights: float = 0.0
    shadows: float = 0.0
    temperature_kelvin: float = 6500.0
    tint: float = 0.0

    def to_filter(self) -> str:
        """编译为 FFmpeg filter_complex 链（可空时返回空串）。"""
        parts: list[str] = []
        if (
            abs(self.brightness) > 1e-6
            or abs(self.contrast) > 1e-6
            or abs(self.saturation) > 1e-6
        ):
            parts.append(
                "eq=brightness={:.3f}:contrast={:.3f}:saturation={:.3f}".format(
                    self.brightness / 100.0,
                    1.0 + self.contrast / 100.0,
                    1.0 + self.saturation / 100.0,
                )
            )
        if abs(self.vibrance) > 1e-6:
            parts.append(f"vibrance=intensity={self.vibrance / 100.0:.3f}")
        if abs(self.highlights) > 1e-6 or abs(self.shadows) > 1e-6:
            parts.append(
                "colorbalance=rs={:.3f}:gs={:.3f}:bs={:.3f}:rh={:.3f}:gh={:.3f}:bh={:.3f}".format(
                    self.shadows / 100.0, self.shadows / 100.0, self.shadows / 100.0,
                    self.highlights / 100.0, self.highlights / 100.0, self.highlights / 100.0,
                )
            )
        if abs(self.temperature_kelvin - 6500.0) > 1e-6:
            parts.append(f"colortemperature=temperature={self.temperature_kelvin:.0f}:mix=1")
        return ",".join(parts)


def grade_spec_from_rules(rules: Mapping[str, Any], *, background_class: str | None = None) -> ColorGradeSpec:
    """从客户档案 color_rules 取档：base 为默认，outdoor 为室外厂区变体。"""
    if not isinstance(rules, Mapping):
        raise ValueError("color_rules 必须是映射（客户档案 profile.color_rules）")
    base = dict(rules.get("base", {}))
    if background_class and "outdoor" in str(background_class).lower():
        outdoor = rules.get("outdoor", {})
        merged = {**base, **outdoor}
    else:
        merged = base
    values = {key: _NEUTRAL[key] for key in SUPPORTED_KEYS}
    for key, value in merged.items():
        if key not in SUPPORTED_KEYS:
            continue
        try:
            values[key] = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"color_rules.{key} 必须是数字: {value!r}") from exc
    temperature = values["temperature_kelvin"]
    # 兼容两种 temperature 语义：
    #   剪映区间（如 [-6,-3] 或单个小数）：负值=偏冷(蓝)→开尔文更高（6500 - 区间均值*120）
    #   开尔文数值（如 6430，analyze_reference 反演输出）：直接使用（1000~40000 内）
    raw_temp = merged.get("temperature")
    if raw_temp is not None:
        try:
            if isinstance(raw_temp, (list, tuple)) and len(raw_temp) == 2:
                shift = (float(raw_temp[0]) + float(raw_temp[1])) / 2.0
            else:
                shift = float(raw_temp)
            if abs(shift) < 200.0:
                # 剪映语义（区间/小数偏移）
                temperature = 6500.0 - shift * 120.0
            else:
                # 开尔文语义（1000~40000 合法值域）
                temperature = max(1000.0, min(40000.0, shift))
        except (TypeError, ValueError):
            pass
    return ColorGradeSpec(
        brightness=values["brightness"],
        contrast=values["contrast"],
        saturation=values["saturation"],
        vibrance=values["vibrance"],
        highlights=values["highlights"],
        shadows=values["shadows"],
        temperature_kelvin=temperature,
        tint=values["tint"],
    )


def apply_color_grade(
    input_path: str | Path,
    output_path: str | Path,
    rules: Mapping[str, Any],
    *,
    background_class: str | None = None,
    ffmpeg: str = "ffmpeg",
) -> Path:
    """对视频应用客户档案调色基线，输出新文件（-c:v libx264，保留音频）。"""
    spec = grade_spec_from_rules(rules, background_class=background_class)
    filters = spec.to_filter()
    command = [ffmpeg, "-v", "error", "-y", "-i", str(input_path)]
    if filters:
        command += ["-vf", filters]
    command += ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "copy"]
    command += [str(output_path)]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"调色失败: {result.stderr[:400]}")
    return Path(output_path)


def grade_still_frame(
    input_path: str | Path,
    output_png: str | Path,
    rules: Mapping[str, Any],
    *,
    background_class: str | None = None,
    at_seconds: float = 1.0,
    ffmpeg: str = "ffmpeg",
) -> Path:
    """对某一帧应用调色基线，输出 PNG（供质检联系表/人工复核）。"""
    spec = grade_spec_from_rules(rules, background_class=background_class)
    filters = spec.to_filter()
    command = [ffmpeg, "-v", "error", "-y", "-ss", str(max(at_seconds, 0.0)), "-i", str(input_path)]
    if filters:
        command += ["-vf", filters]
    command += ["-frames:v", "1", "-update", "1", str(output_png)]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"调色抽帧失败: {result.stderr[:400]}")
    return Path(output_png)


def grade_contact_sheet(
    frames: Sequence[tuple[Path, float]],
    output_jpg: str | Path,
    rules: Mapping[str, Any],
    *,
    background_class: str | None = None,
    grid: tuple[int, int] = (2, 3),
    ffmpeg: str = "ffmpeg",
) -> Path:
    """对多帧生成「原片 vs 调色」联系表（左原右调），供调色基线质检。"""
    from PIL import Image

    graded: list[Path] = []
    original: list[Path] = []
    with tempfile.TemporaryDirectory(prefix="grade_sheet_") as directory:
        for index, (path, at) in enumerate(frames):
            raw = Path(directory) / f"raw_{index}.png"
            subprocess.run(
                [ffmpeg, "-v", "error", "-y", "-ss", str(max(at, 0.0)),
                 "-i", str(path), "-frames:v", "1", "-update", "1", str(raw)],
                check=True,
                capture_output=True,
            )
            original.append(raw)
            graded.append(
                grade_still_frame(
                    path,
                    Path(directory) / f"graded_{index}.png",
                    rules,
                    background_class=background_class,
                    at_seconds=at,
                    ffmpeg=ffmpeg,
                )
            )
        cols = max(int(grid[0]), 1)
        thumb_w, thumb_h = 270, 480
        rows = (len(frames) + cols - 1) // cols
        sheet = Image.new("RGB", ((thumb_w + 8) * 2 * cols + 4, (thumb_h + 8) * rows + 4), (28, 28, 28))
        for index, (raw, graded_path) in enumerate(zip(original, graded)):
            with Image.open(raw) as left, Image.open(graded_path) as right:
                left = left.resize((thumb_w, thumb_h))
                right = right.resize((thumb_w, thumb_h))
            row = index // cols
            col = index % cols
            x = col * (2 * (thumb_w + 8)) + 4
            y = row * (thumb_h + 8) + 4
            sheet.paste(left, (x, y))
            sheet.paste(right, (x + thumb_w + 8, y))
        sheet.save(output_jpg, quality=88)
    return Path(output_jpg)
