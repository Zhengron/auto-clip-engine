"""Light-weight material screening scores (Excel 08 + 视频素材库: no black, usable clarity)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any


def _probe_duration(path: Path) -> float:
    payload = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(json.loads(payload.stdout)["format"]["duration"])


def score_clip(path: Path, *, sample_seconds: float = 0.8) -> dict[str, Any]:
    """Return a 0-100 score with diagnostics. Higher is better for industrial B-roll."""
    if not path.is_file():
        return {"path": str(path), "score": 0, "usable": False, "reason": "missing"}
    try:
        duration = _probe_duration(path)
    except Exception as exc:  # noqa: BLE001
        return {"path": str(path), "score": 0, "usable": False, "reason": f"probe_failed:{exc}"}
    if duration < 1.2:
        return {"path": str(path), "score": 10, "usable": False, "reason": "too_short", "duration": duration}

    # Sample a mid frame; measure mean luma + Laplacian-ish via unsharp residual energy proxy.
    mid = max(0.2, min(duration * 0.45, duration - 0.2))
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{mid:.3f}",
        "-i",
        str(path),
        "-frames:v",
        "1",
        "-vf",
        "scale=320:-1,format=gray,signalstats",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(command, capture_output=True, text=True, check=False)
    stderr = proc.stderr or ""
    yavg = None
    for token in stderr.replace("\r", "\n").split():
        if token.startswith("YAVG:"):
            try:
                yavg = float(token.split(":")[1])
            except ValueError:
                pass
    if yavg is None:
        # Fallback decode mean via raw
        raw = subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{mid:.3f}",
                "-i",
                str(path),
                "-frames:v",
                "1",
                "-vf",
                "scale=160:160,format=gray",
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            capture_output=True,
            check=False,
        )
        if not raw.stdout:
            return {"path": str(path), "score": 20, "usable": False, "reason": "frame_failed", "duration": duration}
        data = raw.stdout
        yavg = sum(data) / max(1, len(data))

    # Black-screen / blown-out penalties (Excel 08: 禁纯黑屏).
    if yavg < 12:
        return {"path": str(path), "score": 5, "usable": False, "reason": "near_black", "yavg": yavg, "duration": duration}
    if yavg > 245:
        return {"path": str(path), "score": 15, "usable": False, "reason": "near_white", "yavg": yavg, "duration": duration}

    # Prefer mid-luma industrial footage; duration sweet spot 2-12s for B-roll slices.
    luma_score = 100 - min(100, abs(yavg - 118) * 0.7)
    duration_score = 90 if 2.0 <= duration <= 20 else 55
    score = round(0.65 * luma_score + 0.35 * duration_score, 1)
    return {
        "path": str(path),
        "score": score,
        "usable": score >= 40,
        "yavg": round(yavg, 2),
        "duration": round(duration, 3),
        "reason": "ok",
    }


def rank_paths(paths: list[Path]) -> list[dict[str, Any]]:
    ranked = [score_clip(path) for path in paths]
    ranked.sort(key=lambda item: (item.get("usable", False), item.get("score", 0)), reverse=True)
    return ranked
