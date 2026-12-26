"""analyze_reference.py — 样片分析器（对标验证前置，备忘 §5 待办）。

职责：从「甲方成片 + 对应原始素材」提取三类风格标准，供引擎校准（D6/D9：风格标准来源，
非像素级复刻对象）：
  1. 调色 LUT 基线（grade）：成片↔素材帧匹配 → luma 百分位反演 → ColorGradeSpec 规则集。
  2. 节奏模板（rhythm）：成片场景切点 + 音频 BPM/节拍 → 段长模板。
  3. 版式特征（layout）：OCR 文本块位置聚类 + 分栏/宫格检测 → 版式原子参数（供 P-B 原子矩阵）。

输出：对标报告 JSON（analysis_reference_<name>.json）+ 可选 3 联对比图（素材原帧|反演调色帧|成片帧）。

模块只做「提取+标定建议」，不修改任何档案；写入由调用方（人工确认后）落地到 profile.json。
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from color_grade import ColorGradeSpec, grade_spec_from_rules
from material_intake import probe_media

# 反演参数 → ColorGradeSpec 百分比标尺的换算：
#   eq.brightness 是 0-255 标尺加性偏移（y'=y+br*255）→ brightness% = shift/255*100
#   eq.contrast 乘性（y'=(y-128)*c+128 近似）→ contrast% = (gain-1)*100
#   eq.saturation 乘性 → saturation% = (gain-1)*100
#   白平衡：wb_b_gain≈1 中性；轻微偏移归零（近中性不做温度标定，避免过调）
BRIGHTNESS_SHIFT_TO_PCT = 100.0 / 255.0

# 分析统计避让区：成片文字/版式密集区（顶部标题/底部标签），取竖直中部 25%-75%
REGION_TOP = 0.25
REGION_BOTTOM = 0.75
MATCH_MIN_CORR = 0.62          # 有效匹配阈值（低=文字干扰重，不用于 LUT 反演）
MATCH_TOPK = 1


@dataclass
class ReferenceAnalysis:
    name: str
    video: Path
    sources_dir: Path
    duration: float
    segments: list[dict[str, Any]]          # 成片分段
    matches: list[dict[str, Any]]           # 成片帧↔素材帧匹配与反演
    grade_median: dict[str, Any]            # 反演中位数（ColorGradeSpec 标尺）
    color_rules: dict[str, Any]             # 可落地档案 color_rules
    rhythm: dict[str, Any]                  # BPM/切点/段长模板
    layout_hints: list[dict[str, Any]] = field(default_factory=list)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "video": str(self.video),
            "sources_dir": str(self.sources_dir),
            "duration": self.duration,
            "segments": self.segments,
            "matches": self.matches,
            "grade_median": self.grade_median,
            "color_rules": self.color_rules,
            "rhythm": self.rhythm,
            "layout_hints": self.layout_hints,
        }


def _run(cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


# ---------------------------------------------------------------- 场景/节奏

def detect_segments(video: str | Path, *, scene_threshold: float = 0.25) -> dict[str, Any]:
    """成片场景切点 → 分段。返回 {duration, cuts, segments:[{start,end,duration}]}。"""
    probe = probe_media(video)
    duration = float(probe.duration_seconds or 0.0)
    result = _run(
        ["ffmpeg", "-v", "info", "-i", str(video),
         "-vf", f"select='gt(scene,{scene_threshold})',showinfo", "-f", "null", "-", "-nostats"]
    )
    import re

    cuts: list[float] = []
    for line in result.stderr.splitlines():
        m = re.search(r"pts_time:([\d.]+)", line)
        if m:
            t = float(m.group(1))
            if t > 0.15 and t < duration - 0.15:
                cuts.append(round(t, 3))
    boundaries = [0.0, *cuts, duration]
    segments = [
        {"start": round(boundaries[i], 3), "end": round(boundaries[i + 1], 3),
         "duration": round(boundaries[i + 1] - boundaries[i], 3)}
        for i in range(len(boundaries) - 1)
    ]
    return {"duration": round(duration, 3), "cuts": cuts, "segments": segments}


def analyze_rhythm(video: str | Path, segments: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """节奏模板：切点 + 段长序列（BPM 估计在 audio_analysis 独立做，这里留口）。"""
    seg_durations = [round(float(s["duration"]), 3) for s in segments]
    return {
        "segment_count": len(seg_durations),
        "segment_durations": seg_durations,
        "avg_segment": round(sum(seg_durations) / len(seg_durations), 3) if seg_durations else 0.0,
        "pattern": seg_durations,
    }


# ---------------------------------------------------------------- 帧匹配与反演

def _load_gray(path: str | Path, size: tuple[int, int] = (32, 56)) -> Any:
    import numpy as np
    from PIL import Image

    im = Image.open(path).convert("L").resize(size)
    return np.asarray(im, dtype=np.float32)


def _sobel(gray: Any) -> Any:
    import numpy as np

    gy = np.abs(np.diff(gray, axis=0))
    gx = np.abs(np.diff(gray, axis=1))
    e = gy[:, :-1] + gx[:-1, :]
    return e / (e.max() + 1e-6)


def _corr(a: Any, b: Any) -> float:
    import numpy as np

    a = a - a.mean()
    b = b - b.mean()
    return float((a * b).sum() / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def match_score(fa: str | Path, fb: str | Path) -> float:
    """灰度+边缘双相关（对调色线性变换鲁棒），0..1。"""
    ga, gb = _load_gray(fa), _load_gray(fb)
    ea, eb = _sobel(ga), _sobel(gb)
    return 0.5 * _corr(ga, gb) + 0.5 * _corr(ea, eb)


def _analysis_region(im: Any) -> Any:
    w, h = im.size
    return im.crop((0, int(h * REGION_TOP), w, int(h * REGION_BOTTOM)))


def color_stats(path: str | Path) -> dict[str, float]:
    """避开文字区的 luma 百分位/饱和度/通道均值统计。"""
    import numpy as np
    from PIL import Image

    im = Image.open(path).convert("RGB")
    reg = _analysis_region(im)
    rgb = np.asarray(reg, dtype=np.float32)
    R, G, B = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    luma = 0.299 * R + 0.587 * G + 0.114 * B
    mx = rgb.max(axis=2)
    mn = rgb.min(axis=2)
    sat = np.where(mx > 0, (mx - mn) / (mx + 1e-9), 0)
    return {
        "luma_pct": [float(np.percentile(luma, p)) for p in (5, 25, 50, 75, 95)],
        "sat_mean": float(sat.mean()),
        "r_med": float(np.median(R)),
        "g_med": float(np.median(G)),
        "b_med": float(np.median(B)),
    }


def invert_grade(src: Mapping[str, float], dst: Mapping[str, float]) -> dict[str, Any]:
    """由 素材(s) → 成片(d) 百分位映射反演：y=a·x+b + 饱和/白平衡/曲线形态。"""
    import numpy as np

    xs = np.array(src["luma_pct"])
    ys = np.array(dst["luma_pct"])
    a, b = np.polyfit(xs, ys, 1)
    resid = float(np.sqrt(np.mean((ys - (a * xs + b)) ** 2)))
    dark_slope = (ys[2] - ys[0]) / (xs[2] - xs[0] + 1e-9)
    bright_slope = (ys[4] - ys[2]) / (xs[4] - xs[2] + 1e-9)
    sat_gain = dst["sat_mean"] / (src["sat_mean"] + 1e-9)
    wb_r = (dst["r_med"] / dst["g_med"]) / (src["r_med"] / src["g_med"] + 1e-9)
    wb_b = (dst["b_med"] / dst["g_med"]) / (src["b_med"] / src["g_med"] + 1e-9)
    return {
        "brightness_shift": round(b, 1),
        "contrast_gain": round(a, 3),
        "fit_residual": round(resid, 1),
        "dark_slope": round(float(dark_slope), 3),
        "bright_slope": round(float(bright_slope), 3),
        "sat_gain": round(sat_gain, 3),
        "wb_r_gain": round(wb_r, 3),
        "wb_b_gain": round(wb_b, 3),
    }


def grade_to_color_rules(pairs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """有效匹配反演中位数 → 可落地 color_rules（ColorGradeSpec 标尺）。

    - brightness：平移/255*100（百分比标尺，与 eq.brightness=x/100 一致）。
    - contrast：饱和映射到对比度；S 曲线倾向用 colorbalance 阴影提亮。
    - saturation：乘性增益 → 百分比。
    - temperature：|wb-1|≤0.02 视为中性（6500）；否则按增益换算偏移（蓝增益大→偏冷→降 K）。
    - 曲线：dark_slope>bright_slope → shadows 提亮；bright_slope<dark_slope → highlights 压暗。
    """
    import numpy as np

    if not pairs:
        raise ValueError("无有效匹配对，无法标定调色基线")
    bright = float(np.median([p["brightness_shift"] for p in pairs])) * BRIGHTNESS_SHIFT_TO_PCT
    contrast = float(np.median([p["contrast_gain"] for p in pairs]))
    sat = float(np.median([p["sat_gain"] for p in pairs]))
    wb_r = float(np.median([p["wb_r_gain"] for p in pairs]))
    wb_b = float(np.median([p["wb_b_gain"] for p in pairs]))
    dark_slope = float(np.median([p["dark_slope"] for p in pairs]))
    bright_slope = float(np.median([p["bright_slope"] for p in pairs]))

    shadows = 0.0
    highlights = 0.0
    curve_delta = dark_slope - bright_slope
    if curve_delta > 0.03:
        # S 曲线强度映射到 SOP 百分比标尺（与现有档案语义范围 5~25 一致，温和）
        shadows = round(min(25.0, max(5.0, curve_delta * 45.0)), 1)
    if bright_slope < dark_slope - 0.03:
        highlights = round(-min(20.0, max(5.0, curve_delta * 35.0)), 1)

    temperature = 6500.0
    if abs(wb_b - 1.0) > 0.02:
        temperature = round(6500.0 - (wb_b - 1.0) * 3000.0, 0)  # 蓝增益>1 → 更冷 → 减 K

    return {
        "brightness": round(bright, 1),
        "contrast": round((contrast - 1.0) * 100.0, 1),
        "saturation": round((sat - 1.0) * 100.0, 1),
        "vibrance": 0.0,
        "highlights": highlights,
        "shadows": shadows,
        "temperature": temperature,
        "tint": 0.0,
    }


# ---------------------------------------------------------------- 主流程

def analyze_reference(
    video: str | Path,
    sources_dir: str | Path,
    out_dir: str | Path,
    *,
    scene_threshold: float = 0.25,
    match_min_corr: float = MATCH_MIN_CORR,
    frames_per_segment: int = 2,
    source_fps: float = 1.0,
    ffmpeg: str = "ffmpeg",
) -> ReferenceAnalysis:
    """端到端样片分析：分段 → 抽帧匹配 → LUT 反演 → 节奏模板。

    抽帧策略：成片每段取中段 2 帧（避开切点）；素材按 fps 均匀抽帧做候选库。
    """
    video = Path(video)
    sources_dir = Path(sources_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    structure = detect_segments(video, scene_threshold=scene_threshold)
    duration = structure["duration"]
    segments = structure["segments"]

    # 成片抽帧
    final_frames: list[tuple[float, Path]] = []
    with tempfile.TemporaryDirectory(prefix="ref_final_") as td:
        tmp = Path(td)
        for index, seg in enumerate(segments):
            s, e = float(seg["start"]), float(seg["end"])
            usable = e - s - 0.4
            if usable <= 0:
                continue
            for k in range(frames_per_segment):
                t = s + 0.2 + usable * (k + 0.5) / frames_per_segment
                out = tmp / f"fin_{index:02d}_{k}.png"
                result = _run([ffmpeg, "-v", "error", "-y", "-ss", str(t), "-i", str(video),
                               "-frames:v", "1", "-update", "1", str(out)])
                if result.returncode == 0 and out.is_file():
                    final_frames.append((t, out))

        # 素材抽帧库
        source_frames: list[Path] = []
        for clip in sorted(sources_dir.glob("*.mp4")):
            probe = probe_media(clip)
            cdur = float(probe.duration_seconds or 0.0)
            for k in range(1, max(1, int(cdur * source_fps)) + 1):
                t = k / source_fps - 0.5 / source_fps
                if t < 0 or t > cdur:
                    continue
                out = tmp / f"src_{clip.stem}_{k:03d}.png"
                result = _run([ffmpeg, "-v", "error", "-y", "-ss", str(t), "-i", str(clip),
                               "-frames:v", "1", "-update", "1", str(out)])
                if result.returncode == 0 and out.is_file():
                    source_frames.append(out)

        # 匹配 + 反演
        matches: list[dict[str, Any]] = []
        for at, ff in final_frames:
            best: tuple[Path, float] | None = None
            for sf in source_frames:
                score = match_score(ff, sf)
                if best is None or score > best[1]:
                    best = (sf, score)
            entry: dict[str, Any] = {
                "final_time": round(at, 3),
                "final_frame": ff.name,
                "source_frame": best[0].name if best else None,
                "corr": round(best[1], 3) if best else 0.0,
            }
            if best and best[1] >= match_min_corr:
                fs = color_stats(ff)
                ss = color_stats(best[0])
                entry["grade"] = invert_grade(ss, fs)
            matches.append(entry)

        valid = [m for m in matches if m.get("grade")]
        color_rules = grade_to_color_rules([m["grade"] for m in valid]) if valid else None
        grade_median = (
            {k: round(float(sum(m["grade"][k] for m in valid) / len(valid)), 3)
             for k in ("brightness_shift", "contrast_gain", "sat_gain", "wb_r_gain", "wb_b_gain", "fit_residual")}
            if valid else None
        )

    rhythm = analyze_rhythm(video, segments)
    analysis = ReferenceAnalysis(
        name=video.stem,
        video=video,
        sources_dir=sources_dir,
        duration=duration,
        segments=segments,
        matches=matches,
        grade_median=grade_median,
        color_rules=color_rules or {},
        rhythm=rhythm,
    )
    report_path = out_dir / f"analysis_reference_{video.stem}.json"
    report_path.write_text(json.dumps(analysis.to_mapping(), ensure_ascii=False, indent=1), encoding="utf-8")
    return analysis


# ---------------------------------------------------------------- 网格精修

GRID_BRIGHTNESS = (0.0, 0.05, 0.08, 0.11, 0.14)
GRID_CONTRAST = (1.0, 1.05, 1.08, 1.12, 1.16)
GRID_SATURATION = (1.0, 1.1, 1.2, 1.3, 1.4)


def grid_refine_lut(
    video: str | Path,
    sources_dir: str | Path,
    analysis: ReferenceAnalysis,
    *,
    max_pairs: int = 6,
    workdir: str | Path | None = None,
    ffmpeg: str = "ffmpeg",
) -> dict[str, Any]:
    """网格精修：在 eq(brightness/contrast/saturation) 空间搜索使「调色帧 vs 成片帧」
    平均距离最小的参数（含饱和度专项距离）。

    适用于成片为「S 曲线对比增强 + 提亮 + 增饱和」且无需 colorbalance 的风格
    （样片实测：加阴影提亮反而失真，见 2026-08-05 分析）。返回最优 color_rules。
    """
    import itertools
    import tempfile
    import numpy as np
    from material_intake import probe_media

    def _stats(p: Path, sat_only: bool = False) -> np.ndarray:
        from PIL import Image

        im = Image.open(p).convert("RGB")
        w, h = im.size
        im = im.crop((0, int(h * REGION_TOP), w, int(h * REGION_BOTTOM)))
        a = np.asarray(im, dtype=np.float32)
        R, G, B = a[..., 0], a[..., 1], a[..., 2]
        luma = 0.299 * R + 0.587 * G + 0.114 * B
        if sat_only:
            mx = a.max(2)
            mn = a.min(2)
            sat = np.where(mx > 0, (mx - mn) / (mx + 1e-9), 0)
            return np.array([sat.mean()])
        return np.array([np.percentile(luma, 5), np.percentile(luma, 50),
                         np.percentile(luma, 95), R.mean(), G.mean(), B.mean()])

    workdir = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="grid_refine_"))
    workdir.mkdir(parents=True, exist_ok=True)

    # 取有效匹配对（final_time + 素材时间），内容同步性由配对相关保证
    valid = [m for m in analysis.matches if m.get("grade") and m["corr"] >= 0.6][:max_pairs]
    pairs: list[tuple[Path, Path]] = []
    for i, m in enumerate(valid):
        fin = workdir / f"fin_{i}.png"
        _run([ffmpeg, "-v", "error", "-y", "-ss", str(m["final_time"]), "-i", str(video),
              "-frames:v", "1", "-update", "1", str(fin)])
        src_clip = _source_clip_for(m["source_frame"], Path(sources_dir))
        if src_clip is None or not fin.is_file():
            continue
        src = workdir / f"src_{i}.png"
        _run([ffmpeg, "-v", "error", "-y", "-ss", str(_source_time_for(m["source_frame"])),
              "-i", str(src_clip), "-frames:v", "1", "-update", "1", str(src)])
        if src.is_file():
            pairs.append((src, fin))
    if len(pairs) < 2:
        raise ValueError("网格精修需要至少 2 个有效匹配对")

    best: tuple[float, float, float, float, float] | None = None
    for br, ct, st in itertools.product(GRID_BRIGHTNESS, GRID_CONTRAST, GRID_SATURATION):
        filt = f"eq=brightness={br}:contrast={ct}:saturation={st}"
        dists: list[float] = []
        sat_dists: list[float] = []
        for i, (src, fin) in enumerate(pairs):
            out = workdir / f"g_{i}.png"
            _run([ffmpeg, "-v", "error", "-y", "-i", str(src), "-vf", filt, str(out)])
            if not out.is_file():
                continue
            dists.append(float(np.abs(_stats(out) - _stats(fin)).mean()))
            sat_dists.append(float(np.abs(_stats(out, True) - _stats(fin, True)).mean()))
        if not dists:
            continue
        luma_dist = float(np.mean(dists))
        sat_dist = float(np.mean(sat_dists))
        score = luma_dist + sat_dist * 8.0   # 饱和距离加权（luma 距离对饱和不敏感）
        if best is None or score < best[0]:
            best = (score, br, ct, st, luma_dist)
    if best is None:
        raise ValueError("网格精修无结果")
    _, br, ct, st, luma_dist = best
    return {
        "brightness": round(br * 100.0, 1),
        "contrast": round((ct - 1.0) * 100.0, 1),
        "saturation": round((st - 1.0) * 100.0, 1),
        "vibrance": 0.0,
        "highlights": 0.0,
        "shadows": 0.0,
        "temperature": 6500.0,
        "tint": 0.0,
        "refine": {"luma_distance": round(luma_dist, 2), "eq": f"eq=brightness={br}:contrast={ct}:saturation={st}"},
    }


# ---------------------------------------------------------------- 3 联对比图

def build_grade_compare_sheet(
    analysis: ReferenceAnalysis,
    out_dir: str | Path,
    *,
    ffmpeg: str = "ffmpeg",
) -> Path:
    """对标对比图：取最多 6 个有效匹配对，输出 3 联（素材原帧|反演调色帧|成片帧）拼接。"""
    from PIL import Image

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    valid = [m for m in analysis.matches if m.get("grade") and m["corr"] >= MATCH_MIN_CORR][:6]
    if not valid:
        raise ValueError("无有效匹配对可作图")

    rules = analysis.color_rules
    spec = grade_spec_from_rules({"base": rules})
    thumb_w, thumb_h = 270, 480
    gap = 6
    cols = 3
    rows = (len(valid) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (thumb_w + gap) + gap, rows * (thumb_h + gap) + gap + 34), (24, 24, 24))
    from PIL import ImageDraw, ImageFont

    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(str(Path(__file__).resolve().parent / "font_hei.ttf"), 22)
    draw.text((gap, 6), f"{analysis.name} | LUT反演对标 | 每对:素材原帧|反演帧|成片帧", fill=(255, 255, 255, 255), font=font)

    src_map = {m["source_frame"]: None for m in valid}
    with tempfile.TemporaryDirectory(prefix="ref_sheet_") as td:
        td = Path(td)
        panel_index = 0
        for match in valid:
            final_t = match["final_time"]
            final_png = td / f"final_{panel_index}.png"
            _run([ffmpeg, "-v", "error", "-y", "-ss", str(final_t), "-i", str(analysis.video),
                  "-frames:v", "1", "-update", "1", str(final_png)])
            # 源帧路径在分析期用的是临时目录，这里重新按时间从素材抽取
            src_clip = _source_clip_for(match["source_frame"], analysis.sources_dir)
            if src_clip is None:
                continue
            src_t = _source_time_for(match["source_frame"])
            src_png = td / f"src_{panel_index}.png"
            _run([ffmpeg, "-v", "error", "-y", "-ss", str(src_t), "-i", str(src_clip),
                  "-frames:v", "1", "-update", "1", str(src_png)])
            graded_png = td / f"graded_{panel_index}.png"
            _apply_grade_to_png(src_png, graded_png, spec, ffmpeg=ffmpeg)

            panels = [Image.open(src_png).convert("RGB"), Image.open(graded_png), Image.open(final_png).convert("RGB")]
            panels = [p.resize((thumb_w, thumb_h), Image.LANCZOS) for p in panels]
            row = panel_index // cols
            col = panel_index % cols
            x = gap + col * (3 * (thumb_w + gap))
            y = 34 + row * (thumb_h + gap)
            for j, p in enumerate(panels):
                sheet.paste(p, (x + j * (thumb_w + gap), y))
            panel_index += 1

    out = out_dir / f"grade_compare_{analysis.name}.jpg"
    sheet.save(out, quality=90)
    return out


def _source_clip_for(source_frame: str | None, sources_dir: Path) -> Path | None:
    """从 source_frame 文件名（src_<clip>_<t>.png）还原素材路径。"""
    if not source_frame:
        return None
    stem = source_frame.replace("src_", "").rsplit("_", 1)[0]
    for suffix in (".mp4",):
        candidate = sources_dir / f"{stem}{suffix}"
        if candidate.is_file():
            return candidate
    return None


def _source_time_for(source_frame: str | None) -> float:
    if not source_frame:
        return 0.0
    try:
        return float(source_frame.rsplit("_", 1)[1].replace(".png", "")) / 1.0 - 0.5
    except (ValueError, IndexError):
        return 0.0


def _apply_grade_to_png(src: Path, dst: Path, spec: ColorGradeSpec, *, ffmpeg: str = "ffmpeg") -> None:
    filters = spec.to_filter()
    command = [ffmpeg, "-v", "error", "-y", "-i", str(src)]
    if filters:
        command += ["-vf", filters]
    command += [str(dst)]
    result = _run(command)
    if result.returncode != 0:
        raise RuntimeError(f"调色抽帧失败: {result.stderr[:200]}")


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="样片分析器：LUT 提取 + 节奏模板")
    parser.add_argument("--video", required=True, help="甲方成片路径")
    parser.add_argument("--sources", required=True, help="对应原始素材目录")
    parser.add_argument("--out", required=True, help="输出目录（JSON + 对比图）")
    parser.add_argument("--sheet", action="store_true", help="同时输出 3 联 LUT 对标图")
    args = parser.parse_args()

    analysis = analyze_reference(args.video, args.sources, args.out)
    print(json.dumps(analysis.to_mapping(), ensure_ascii=False, indent=1))
    if args.sheet:
        sheet = build_grade_compare_sheet(analysis, args.out)
        print(f"对比图: {sheet}")


if __name__ == "__main__":
    main()
