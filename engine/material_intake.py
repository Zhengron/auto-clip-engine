"""素材预筛入库（甲方需求：预处理→预筛→符合要求的入库，不符合的人工复核）。

P1-1：物理质量粗筛（纯本地，无 GPU 依赖）。
- probe_media: ffprobe 时长/分辨率/帧率/音频流。
- estimate_frame_quality: 亮度/过曝欠曝/模糊（Laplacian 方差）。
- estimate_motion: 帧间差异（手持抖动/剧烈运动信号）。
- audio_quality: 响度/静音比（volumedetect + silencedetect）。
- talking_head_evidence: 复用 face_blur 角色 sidecar 判断「客户出镜」。
- screen_material: 综合打分 → 三档处置（approved 入库 / review 复核 / rejected 废弃）+ 优先级。

语义层（ASR + 语义分类 + 口播优质优先）在阶段 B/C 接入（material_intake.semantic）。
"""
from __future__ import annotations

import json
import random
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

# 输出规格基线（Excel 08_素材与画面要求 + SOP §16）
MIN_DURATION_SECONDS = 3.0          # 单镜可用时长下限
MIN_SHORT_SIDE = 720                # 短边像素下限（可裁切入 1080x1920）
MIN_FPS = 24.0
MAX_OVEREXPOSURE_RATIO = 0.30       # 亮部过曝占比上限
MAX_UNDEREXPOSURE_RATIO = 0.40      # 暗部欠曝占比上限
MIN_LUMINANCE = 40.0
MAX_LUMINANCE = 220.0
MIN_LAPLACIAN_VAR = 60.0            # 模糊（方差低于该值=清晰度不足）
MAX_SILENCE_RATIO = 0.85            # 有口播/内容音的素材静音占比上限
MIN_MEAN_VOLUME_DB = -40.0          # 音轨过低视为无有效音频

REVIEW_STATUSES = ("approved", "needs_review", "rejected")
DECISION_REJECT = "rejected"
DECISION_REVIEW = "needs_review"
DECISION_APPROVE = "approved"


@dataclass(frozen=True)
class MediaProbe:
    """ffprobe 基础信息。"""
    duration_seconds: float | None
    width: int | None
    height: int | None
    fps: float | None
    has_video: bool
    has_audio: bool
    rotation: float = 0.0


@dataclass(frozen=True)
class FrameQuality:
    """单帧/采样帧质量指标。"""
    mean_luminance: float
    overexposure_ratio: float
    underexposure_ratio: float
    laplacian_variance: float


@dataclass(frozen=True)
class MotionEstimate:
    mean_frame_diff: float        # 0-1 归一化帧间差异
    unstable: bool                # 高抖动信号（手持剧烈晃动）


@dataclass(frozen=True)
class AudioQuality:
    mean_volume_db: float | None
    max_volume_db: float | None
    silence_ratio: float          # 0-1
    has_speech_like_audio: bool   # 有内容音（响度足够且非全静音）


@dataclass
class ScreenResult:
    """一次素材预筛的完整结论。"""
    asset_id: str
    decision: str                  # approved / needs_review / rejected
    priority_score: float          # 0-100，越大越优先剪辑
    quality_score: float           # 0-1（与 asset_catalog 对齐）
    reasons: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    talking_head: bool = False
    semantic_tags: list[str] = field(default_factory=list)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "decision": self.decision,
            "priority_score": round(self.priority_score, 1),
            "quality_score": round(self.quality_score, 3),
            "talking_head": self.talking_head,
            "semantic_tags": list(self.semantic_tags),
            "reasons": list(self.reasons),
            "metrics": self.metrics,
        }


# ---------------------------------------------------------------------------
# 探针（纯本地，无 GPU）
# ---------------------------------------------------------------------------

def _run(cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def probe_media(path: str | Path, *, ffprobe: str = "ffprobe") -> MediaProbe:
    """ffprobe 读取基础信息；文件缺失/不可解析返回空探针。"""
    result = _run(
        [
            ffprobe, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,width,height,avg_frame_rate,r_frame_rate:stream_tags=rotate",
            "-of", "json", str(path),
        ]
    )
    if result.returncode != 0:
        return MediaProbe(None, None, None, None, False, False)
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        return MediaProbe(None, None, None, None, False, False)
    streams = payload.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        return MediaProbe(None, None, None, None, False, audio is not None)
    duration = None
    try:
        duration = float(payload.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        pass
    fps: float | None = None
    rate = video.get("avg_frame_rate") or video.get("r_frame_rate") or ""
    m = re.match(r"^(\d+)/(\d+)$", rate)
    if m:
        den = int(m.group(2))
        fps = int(m.group(1)) / den if den else None
    rotation = 0.0
    try:
        rotation = float(video.get("tags", {}).get("rotate", 0.0))
    except (TypeError, ValueError):
        pass
    return MediaProbe(
        duration_seconds=duration,
        width=int(video.get("width") or 0) or None,
        height=int(video.get("height") or 0) or None,
        fps=fps,
        has_video=True,
        has_audio=audio is not None,
        rotation=rotation,
    )


def _extract_gray_frame(path: str | Path, *, at_seconds: float = 1.0, ffmpeg: str = "ffmpeg") -> Any:
    """抽取一帧灰度图（PIL Image 'L'）；失败返回 None。"""
    from PIL import Image

    with tempfile.TemporaryDirectory(prefix="material_intake_") as directory:
        out = Path(directory) / "frame.png"
        result = _run(
            [
                ffmpeg, "-v", "error", "-y", "-ss", str(max(at_seconds, 0.0)),
                "-i", str(path), "-frames:v", "1", "-update", "1", str(out),
            ]
        )
        if result.returncode != 0 or not out.exists():
            return None
        try:
            with Image.open(out) as image:
                return image.convert("L").copy()
        except Exception:
            return None


def estimate_frame_quality(path: str | Path, *, at_seconds: float = 1.0) -> FrameQuality | None:
    """亮度/过曝/欠曝/模糊（Laplacian 方差）。"""
    import numpy as np
    from PIL import ImageFilter

    gray = _extract_gray_frame(path, at_seconds=at_seconds)
    if gray is None:
        return None
    pixels = np.asarray(gray, dtype=np.float32)
    if pixels.size == 0:
        return None
    mean_luminance = float(pixels.mean())
    overexposure_ratio = float((pixels >= 235).mean())
    underexposure_ratio = float((pixels <= 20).mean())
    # 边缘能量（FIND_EDGES≈Laplacian 一阶近似），低=模糊
    lap = np.asarray(gray.filter(ImageFilter.FIND_EDGES), dtype=np.float32)
    var = float(np.var(lap))
    return FrameQuality(mean_luminance, overexposure_ratio, underexposure_ratio, var)


def estimate_motion(path: str | Path, *, samples: int = 5) -> MotionEstimate:
    """采样多帧平均归一化帧间差异；高差异=剧烈运动/抖动信号。"""
    import numpy as np

    frames: list[Any] = []
    for index in range(samples):
        frame = _extract_gray_frame(path, at_seconds=0.4 + index * 0.6)
        if frame is not None:
            frames.append(np.asarray(frame.resize((160, 284)), dtype=np.float32))
    if len(frames) < 2:
        return MotionEstimate(mean_frame_diff=0.0, unstable=False)
    diffs = [float(np.mean(np.abs(frames[i] - frames[i + 1])) / 255.0) for i in range(len(frames) - 1)]
    mean_diff = sum(diffs) / len(diffs)
    return MotionEstimate(mean_frame_diff=mean_diff, unstable=mean_diff > 0.18)


def audio_quality(path: str | Path) -> AudioQuality:
    """响度（volumedetect）+ 静音占比（silencedetect）。"""
    if probe_media(path).has_audio is False:
        return AudioQuality(None, None, 1.0, False)
    volume = _run(
        ["ffmpeg", "-v", "info", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"]
    )
    mean_db = max_db = None
    for line in volume.stderr.splitlines():
        text = line.strip()
        if "mean_volume:" in text:
            try:
                mean_db = float(text.split(":", 1)[1].strip().rstrip(" dB"))
            except ValueError:
                pass
        elif "max_volume:" in text:
            try:
                max_db = float(text.split(":", 1)[1].strip().rstrip(" dB"))
            except ValueError:
                pass
    probe = probe_media(path)
    duration = probe.duration_seconds or 0.0
    silence_ratio = 0.0
    if duration > 0 and volume.returncode == 0:
        silence = _run(
            ["ffmpeg", "-v", "info", "-i", str(path), "-af", "silencedetect=noise=-35dB:d=0.8", "-f", "null", "-"]
        )
        silenced = 0.0
        for line in silence.stderr.splitlines():
            text = line.strip()
            if "silence_start:" in text:
                try:
                    silenced += float(text.split(":", 1)[1].strip())
                except ValueError:
                    pass
            elif "silence_end:" in text:
                try:
                    silenced -= float(text.split(":", 1)[1].strip())
                except ValueError:
                    pass
        silence_ratio = min(1.0, max(0.0, silenced / duration))
    has_speech_like = mean_db is not None and mean_db > MIN_MEAN_VOLUME_DB and silence_ratio < MAX_SILENCE_RATIO
    return AudioQuality(mean_db, max_db, round(silence_ratio, 3), has_speech_like)


def talking_head_evidence(path: str | Path, sidecar: Path | None) -> bool:
    """复用 face_blur 角色 sidecar：存在 customer_regions 即视为「客户出镜」。"""
    if sidecar is None or not sidecar.is_file():
        return False
    try:
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return False
    for segment in payload.get("segments", []):
        if segment.get("customer_regions"):
            return True
    return False


# ---------------------------------------------------------------------------
# 综合筛选
# ---------------------------------------------------------------------------

def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def screen_material(
    asset_id: str,
    path: str | Path,
    *,
    sidecar: Path | None = None,
    profile: Mapping[str, Any] | None = None,
    min_duration: float = MIN_DURATION_SECONDS,
) -> ScreenResult:
    """物理指标粗筛 + 三档处置 + 优先级评分。

    硬性不合格 → rejected；质量好且(出镜/干净) → approved；其余 → needs_review。
    优先级 0-100：质量 0-60 + 出镜 0-25 + 时长适配 0-10 + 可用性 0-5。
    """
    reasons: list[str] = []
    metrics: dict[str, Any] = {}
    hard_reject: list[str] = []  # 硬性不合格标志（直接 rejected）

    probe = probe_media(path)
    metrics["probe"] = {
        "duration_seconds": probe.duration_seconds,
        "width": probe.width,
        "height": probe.height,
        "fps": probe.fps,
        "has_video": probe.has_video,
        "has_audio": probe.has_audio,
        "rotation": probe.rotation,
    }
    if not probe.has_video:
        return ScreenResult(asset_id, DECISION_REJECT, 0.0, 0.0, ["无视频流"], metrics)
    duration = probe.duration_seconds or 0.0
    if duration < min_duration:
        reasons.append(f"时长 {duration:.1f}s 低于 {min_duration:.0f}s 下限")
        hard_reject.append("too_short")
    short_side = min(probe.width or 0, probe.height or 0)
    if short_side and short_side < MIN_SHORT_SIDE:
        reasons.append(f"短边 {short_side}px 低于 {MIN_SHORT_SIDE}px")
        hard_reject.append("too_small")
    if probe.fps is not None and probe.fps < MIN_FPS:
        reasons.append(f"帧率 {probe.fps:.1f} 低于 {MIN_FPS:.0f}")

    frame = estimate_frame_quality(path)
    if frame is not None:
        metrics["frame"] = {
            "mean_luminance": round(frame.mean_luminance, 1),
            "overexposure_ratio": round(frame.overexposure_ratio, 3),
            "underexposure_ratio": round(frame.underexposure_ratio, 3),
            "laplacian_variance": round(frame.laplacian_variance, 1),
        }
        if frame.mean_luminance < MIN_LUMINANCE or frame.mean_luminance > MAX_LUMINANCE:
            reasons.append(f"亮度 {frame.mean_luminance:.0f} 超出 [{MIN_LUMINANCE:.0f},{MAX_LUMINANCE:.0f}]")
        if frame.overexposure_ratio > MAX_OVEREXPOSURE_RATIO:
            reasons.append(f"过曝占比 {frame.overexposure_ratio:.0%} 超 {MAX_OVEREXPOSURE_RATIO:.0%}")
        if frame.underexposure_ratio > MAX_UNDEREXPOSURE_RATIO:
            reasons.append(f"欠曝占比 {frame.underexposure_ratio:.0%} 超 {MAX_UNDEREXPOSURE_RATIO:.0%}")
        if frame.laplacian_variance < MIN_LAPLACIAN_VAR:
            reasons.append(f"清晰度不足（Laplacian {frame.laplacian_variance:.0f} < {MIN_LAPLACIAN_VAR:.0f}）")
            if frame.laplacian_variance < 20:
                hard_reject.append("too_blurry")

    motion = estimate_motion(path)
    metrics["motion"] = {"mean_frame_diff": round(motion.mean_frame_diff, 3), "unstable": motion.unstable}
    if motion.unstable:
        reasons.append("画面剧烈运动/抖动信号")

    audio = audio_quality(path)
    metrics["audio"] = {
        "mean_volume_db": audio.mean_volume_db,
        "max_volume_db": audio.max_volume_db,
        "silence_ratio": audio.silence_ratio,
        "has_speech_like_audio": audio.has_speech_like_audio,
    }

    talking = talking_head_evidence(path, sidecar)
    metrics["talking_head"] = talking

    # 硬性不合格
    if hard_reject:
        return ScreenResult(
            asset_id, DECISION_REJECT,
            priority_score=0.0, quality_score=0.0,
            reasons=reasons, metrics=metrics, talking_head=talking,
        )

    # 质量分（0-1）
    quality_score = 1.0
    if frame is not None:
        lum = _clamp(1.0 - abs(frame.mean_luminance - 130.0) / 130.0)
        exp = _clamp(1.0 - frame.overexposure_ratio * 2.0)
        und = _clamp(1.0 - frame.underexposure_ratio * 1.5)
        sharp = _clamp(frame.laplacian_variance / 400.0)
        quality_score = 0.35 * lum + 0.2 * exp + 0.2 * und + 0.25 * sharp
    if not probe.has_audio:
        quality_score *= 0.9
    elif audio.silence_ratio >= MAX_SILENCE_RATIO:
        quality_score *= 0.85
    quality_score = round(_clamp(quality_score), 3)

    # 优先级（0-100）
    priority = quality_score * 60.0
    if talking:
        priority += 25.0
        reasons.append("客户出镜素材（优质优先）")
    priority += _clamp(duration / 30.0) * 10.0  # 时长适配（3-30s 理想区间）
    priority += 5.0 if not reasons else 0.0
    priority = round(_clamp(priority, 0.0, 100.0), 1)

    if quality_score >= 0.72 and not reasons:
        decision = DECISION_APPROVE
    else:
        decision = DECISION_REVIEW
        if not reasons:
            reasons.append("综合质量中等，需人工复核")
    return ScreenResult(asset_id, decision, priority, quality_score, reasons, metrics, talking)


def screen_catalog(
    catalog: Any,
    *,
    sidecar_dir: str | Path | None = None,
    limit: int | None = None,
) -> list[ScreenResult]:
    """对资产目录逐条预筛（只读，不改写目录）。

    结果供三档复核队列展示；确认后由 apply_screening + persist_catalog 写回。
    """
    results: list[ScreenResult] = []
    sidecar_dir = Path(sidecar_dir) if sidecar_dir else None
    for index, record in enumerate(catalog.records):
        if limit is not None and index >= limit:
            break
        path = catalog.resolve_path(record)
        if not path.is_file():
            results.append(ScreenResult(record.asset_id, DECISION_REVIEW, 0.0, record.quality_score, ["素材文件缺失"], {}))
            continue
        sidecar = None
        if sidecar_dir is not None:
            candidate = sidecar_dir / f"{path.stem}.roles.json"
            if candidate.is_file():
                sidecar = candidate
        results.append(screen_material(record.asset_id, path, sidecar=sidecar))
    return results


def apply_screening(catalog: Any, results: Sequence[ScreenResult]) -> list[Any]:
    """按预筛结果生成新记录列表（AssetRecord 为 frozen，用 dataclasses.replace）。"""
    from dataclasses import replace

    by_id = {result.asset_id: result for result in results}
    updated: list[Any] = []
    for record in catalog.records:
        result = by_id.get(record.asset_id)
        if result is None:
            updated.append(record)
            continue
        duration = result.metrics.get("probe", {}).get("duration_seconds")
        notes = "intake:" + ("；".join(result.reasons) if result.reasons else "ok")
        updated.append(
            replace(
                record,
                review_status=result.decision,
                quality_score=result.quality_score,
                duration_seconds=float(duration) if duration else record.duration_seconds,
                notes=notes,
            )
        )
    return updated


def persist_catalog(catalog: Any, records: Sequence[Any], *, path: str | Path | None = None) -> Path:
    """把更新后的记录写回资产目录 JSON（默认写回原文件）。"""
    import json as _json
    from asset_catalog import CATALOG_SCHEMA_VERSION

    target = Path(path) if path else catalog.catalog_path
    if target is None:
        raise ValueError("catalog has no catalog_path; pass an explicit path")
    payload = {
        "schema_version": CATALOG_SCHEMA_VERSION,
        "project": catalog.project,
        "coordinate_system": catalog.coordinate_system,
        "records": [record.to_mapping() for record in records],
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return target


def intake_pool(
    pool_dir: str | Path,
    *,
    shot_type: str,
    location: str,
    privacy: str,
    prefix: str = "intake",
    sidecar_dir: str | Path | None = None,
    limit: int | None = None,
    recursive: bool = False,
    seed: int | None = None,
    progress=None,
) -> list[ScreenResult]:
    """扫描一个素材池目录，逐条预筛，产出入库队列（任意客户素材流入入口）。

    产物是 ScreenResult 列表；approved 可直接入库，needs_review 进人工复核队列，
    rejected 归档。素材文件名去扩展名作为 asset_id 基座。
    """
    pool = Path(pool_dir)
    if not pool.is_dir():
        raise ValueError(f"素材池目录不存在: {pool}")
    extensions = {".mp4", ".mov", ".m4v", ".avi", ".mkv"}
    sidecar_dir_path = Path(sidecar_dir) if sidecar_dir else None
    results: list[ScreenResult] = []
    videos = [video for video in (pool.rglob("*") if recursive else pool.iterdir()) if video.is_file() and video.suffix.lower() in extensions]
    videos.sort()
    if seed is not None:
        random.Random(seed).shuffle(videos)
    for index, video in enumerate(videos):
        if limit is not None and len(results) >= limit:
            break
        sidecar = None
        if sidecar_dir_path is not None:
            candidate = sidecar_dir_path / f"{video.stem}.roles.json"
            if candidate.is_file():
                sidecar = candidate
        relative_parts = [part.lower() for part in video.relative_to(pool).parts[:-1]]
        joined_parts = "/".join(relative_parts)
        inferred_shot_type = shot_type
        inferred_location = location
        inferred_privacy = privacy
        if shot_type == "auto":
            if "customer_site" in joined_parts:
                inferred_shot_type = "customer_site"
            elif "office" in joined_parts or "company" in joined_parts:
                inferred_shot_type = "workshop"
            elif "broll" in joined_parts:
                inferred_shot_type = "product_full"
            else:
                inferred_shot_type = "unverified"
        if location == "auto":
            inferred_location = "customer_factory" if "customer_site" in joined_parts else "company_office" if "office" in joined_parts else "unverified"
        if privacy == "auto":
            if "customer_site_selective" in joined_parts or "customer_site_blurred" in joined_parts:
                inferred_privacy = "customers_selectively_blurred"
            elif "customer_site" in joined_parts:
                inferred_privacy = "customers_unblurred"
            elif "office" in joined_parts or "broll" in joined_parts:
                inferred_privacy = "internal_staff_or_no_people"
            else:
                inferred_privacy = "unverified"
        asset_id = f"{prefix}_{inferred_shot_type}_{video.stem}"[:80]
        result = screen_material(asset_id, video, sidecar=sidecar)
        result.metrics.setdefault("intake", {}).update(
            {
                "source_path": str(video.resolve()),
                "source_pool": str(video.parent.relative_to(pool)) or pool.name,
                "shot_type": inferred_shot_type,
                "location": inferred_location,
                "privacy": inferred_privacy,
            }
        )
        results.append(result)
        if progress is not None:
            progress(len(results), len(videos), video.name)
    return results


def summarize(results: Sequence[ScreenResult]) -> dict[str, int]:
    summary: dict[str, int] = {"approved": 0, "needs_review": 0, "rejected": 0}
    for result in results:
        summary[result.decision] = summary.get(result.decision, 0) + 1
    return summary


def main(argv: list[str] | None = None) -> int:
    """python material_intake.py --pool <目录> --shot-type <类型> --location <位置> --privacy <状态> [--limit N]"""
    import argparse

    parser = argparse.ArgumentParser(description="素材预筛入库（物理质量粗筛 + 三档处置）")
    parser.add_argument("--pool", required=True, help="素材池目录")
    parser.add_argument("--shot-type", default="unverified")
    parser.add_argument("--location", default="unverified")
    parser.add_argument("--privacy", default="needs_review")
    parser.add_argument("--sidecar-dir", help="face_blur 角色 sidecar 目录（roles.json）")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--recursive", action="store_true")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--json", action="store_true", help="输出 JSON（供数字员工平台解析）")
    args = parser.parse_args(argv)

    results = intake_pool(
        args.pool,
        shot_type=args.shot_type,
        location=args.location,
        privacy=args.privacy,
        sidecar_dir=args.sidecar_dir,
        limit=args.limit,
        recursive=args.recursive,
        seed=args.seed,
    )
    if args.json:
        import json as _json

        print(_json.dumps([result.to_mapping() for result in results], ensure_ascii=False, indent=1))
        return 0
    summary = summarize(results)
    print(f"[INTAKE] 素材数={len(results)} 三档: {summary}")
    for result in results:
        flag = "✅" if result.decision == "approved" else ("🟡" if result.decision == "needs_review" else "❌")
        print(
            f"  {flag} {result.asset_id[:50]:<52} {result.decision:<12} "
            f"q={result.quality_score:.2f} p={result.priority_score:>5.1f} {result.reasons[:2]}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
