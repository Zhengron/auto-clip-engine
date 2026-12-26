"""音效与卡点引擎（P1-2d）：转场音效层 + BPM 卡点对齐 + 音频三层预算。

SOP §15：
- 音轨最多 3 层（人声 / BGM / 少量转场音效），转场音效受控音量。
- BGM 结尾淡出 0.5s；有旁白时 BGM 侧链压低（复用 assemble 的 sidechaincompress）。
- 卡点：画面切点对齐音乐强拍（BPM 网格），容差内移动切点。

音效库为「白名单」：本地 wav 目录（客户档案 audio/sfx/）或内置合成音（短噪声脉冲），
不引入未授权音效资产。
"""
from __future__ import annotations

import math
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

SFX_WHITELIST = ("whoosh", "impact", "click", "whoosh_soft")
DEFAULT_SFX_VOLUME_DB = -20.0
MAX_AUDIO_LAYERS = 3


@dataclass(frozen=True)
class BeatGrid:
    bpm: float
    beat_seconds: float
    total_beats: int

    def nearest_beat(self, seconds: float, *, tolerance: float = 0.25) -> float:
        """返回离 seconds 最近的节拍时间；超过容差则原样返回。"""
        beat_index = round(seconds / self.beat_seconds)
        candidate = beat_index * self.beat_seconds
        if abs(candidate - seconds) <= tolerance:
            return round(candidate, 3)
        return round(seconds, 3)


def build_beat_grid(bpm: float | None, duration_seconds: float) -> BeatGrid:
    if bpm is None or bpm <= 0:
        return BeatGrid(bpm=0.0, beat_seconds=1.0, total_beats=0)
    beat_seconds = 60.0 / bpm
    return BeatGrid(bpm=bpm, beat_seconds=beat_seconds, total_beats=int(duration_seconds / beat_seconds))


def align_cut_times(cuts: Sequence[float], grid: BeatGrid, *, tolerance: float = 0.25) -> list[float]:
    """把分镜切点对齐到节拍网格（容差内移动，超出容差保留原值）。"""
    return [grid.nearest_beat(cut, tolerance=tolerance) for cut in cuts]


def transition_sfx_plan(
    cut_times: Sequence[float],
    *,
    sfx_name: str = "whoosh_soft",
    volume_db: float = DEFAULT_SFX_VOLUME_DB,
) -> list[dict[str, Any]]:
    """为每个切点生成转场音效事件（除硬切外全部注入）。"""
    if sfx_name not in SFX_WHITELIST:
        raise ValueError(f"转场音效不在白名单: {sfx_name}")
    return [
        {"at_seconds": round(cut, 3), "sfx": sfx_name, "volume_db": volume_db}
        for cut in cut_times
    ]


def audio_layer_budget_check(layers: Sequence[str]) -> list[str]:
    """SOP §15 音频三层预算：人声/BGM/转场音效。返回违规项。"""
    violations: list[str] = []
    if len(layers) > MAX_AUDIO_LAYERS:
        violations.append(f"音频层 {len(layers)} 超过上限 {MAX_AUDIO_LAYERS}")
    if layers.count("voiceover") > 1:
        violations.append("人声层多于 1 层")
    if layers.count("bgm") > 1:
        violations.append("BGM 层多于 1 层")
    return violations


def _synthesize_sfx(sfx_name: str, out_path: Path, *, duration: float = 0.25) -> Path:
    """本地合成白名单音效（无授权资产时兜底）：whoosh 用噪声+淡入淡出包络。"""
    if sfx_name in ("whoosh", "whoosh_soft"):
        # 白噪声 → 低通 → 指数衰减包络 ≈ 短促空气声
        cmd = [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", f"anoisesrc=color=pink:duration={duration}:amplitude=0.9",
            "-af", f"lowpass=f=1800,afade=t=in:st=0:d=0.08,afade=t=out:st={max(0.0, duration - 0.17):.3f}:d=0.17,volume=0.9",
            "-ar", "24000", "-ac", "1", str(out_path),
        ]
    elif sfx_name == "impact":
        cmd = [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", f"sine=frequency=110:duration={duration}:sample_rate=24000",
            "-af", "afade=t=in:st=0:d=0.005,afade=t=out:st=0.08:d=0.17,volume=1.2",
            "-ar", "24000", "-ac", "1", str(out_path),
        ]
    else:  # click
        cmd = [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", f"sine=frequency=880:duration=0.06:sample_rate=24000",
            "-af", "afade=t=out:st=0.02:d=0.04,volume=1.0",
            "-ar", "24000", "-ac", "1", str(out_path),
        ]
    subprocess.run(cmd, check=True, capture_output=True)
    return out_path


def build_sfx_mix(
    sfx_events: Sequence[Mapping[str, Any]],
    output_mix: str | Path,
    *,
    total_duration: float,
    ffmpeg: str = "ffmpeg",
    sfx_dir: str | Path | None = None,
) -> Path:
    """把转场音效事件混合为一条单声道轨（可并入成片 BGM 轨或作为独立草稿音轨）。"""
    sfx_dir_path = Path(sfx_dir) if sfx_dir else None
    with tempfile.TemporaryDirectory(prefix="sfx_mix_") as directory:
        inputs: list[str] = []
        filters: list[str] = []
        for index, event in enumerate(sfx_events):
            name = str(event["sfx"])
            if sfx_dir_path is not None:
                candidate = sfx_dir_path / f"{name}.wav"
                source = candidate if candidate.is_file() else None
            else:
                source = None
            if source is None:
                synthesized = Path(directory) / f"{name}_{index}.wav"
                _synthesize_sfx(name, synthesized)
                source = synthesized
            at = float(event["at_seconds"])
            volume_db = float(event.get("volume_db", DEFAULT_SFX_VOLUME_DB))
            inputs.extend(["-i", str(source)])
            # adelay 到切点 + 音量
            filters.append(
                f"[{index}:a]adelay={int(at * 1000)}|{int(at * 1000)},volume={10 ** (volume_db / 20.0):.3f}[s{index}]"
            )
        if not filters:
            raise ValueError("no sfx events to mix")
        mix_inputs = "".join(f"[s{index}]" for index in range(len(sfx_events)))
        filters.append(f"{mix_inputs}amix=inputs={len(sfx_events)}:duration=longest:normalize=0,atrim=0:{total_duration:.3f}[out]")
        result = subprocess.run(
            [ffmpeg, "-v", "error", "-y", *inputs, "-filter_complex", ";".join(filters),
             "-map", "[out]", "-ar", "24000", "-ac", "1", str(output_mix)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0:
            raise RuntimeError(f"音效混合失败: {result.stderr[:400]}")
    return Path(output_mix)
