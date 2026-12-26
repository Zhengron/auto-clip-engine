"""Analyze licensed BGM and reference-sample audio without cloud dependencies."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parents[1]
DEFAULT_MUSIC_ROOT = PROJECT_ROOT / "source_assets" / "material" / "attention_point_music"
DEFAULT_OUTPUT = PROJECT_ROOT / "governance" / "standards" / "audio" / "bgm_audio_analysis_20260729.json"
REFERENCE_VIDEOS = {
    "ST-01": "source_assets/material/new-sample-video/2.mp4",
    "ST-02": "source_assets/material/new-sample-video/1.mp4",
    "ST-03": "source_assets/material/new-sample-video/3.mp4",
    "ST-04": "source_assets/material/old-sample-video/type_1_sample_01.mp4",
    "ST-05": "source_assets/material/old-sample-video/type_2_sample_01.mp4",
    "ST-06": "source_assets/material/old-sample-video/type_2_sample_02.mp4",
}


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=True, capture_output=True, text=True)


def _duration_seconds(path: Path) -> float:
    payload = json.loads(_run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)]).stdout)
    return round(float(payload["format"]["duration"]), 3)


def _decode_mono(path: Path, seconds: float = 45.0, sample_rate: int = 22050) -> np.ndarray:
    payload = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-t", str(seconds), "-i", str(path), "-vn", "-ac", "1", "-ar", str(sample_rate), "-f", "f32le", "pipe:1"],
        check=True,
        capture_output=True,
    ).stdout
    return np.frombuffer(payload, dtype=np.float32)


def _estimate_bpm(onsets: np.ndarray, frames_per_second: float) -> float | None:
    if len(onsets) < 100 or float(onsets.std()) < 1e-6:
        return None
    signal = onsets - onsets.mean()
    correlation = np.correlate(signal, signal, mode="full")[len(signal) - 1 :]
    lo, hi = int(frames_per_second * 60 / 180), int(frames_per_second * 60 / 60)
    if hi <= lo or hi >= len(correlation):
        return None
    lag = lo + int(np.argmax(correlation[lo:hi]))
    return round(60 * frames_per_second / lag, 1)


def _features(path: Path) -> dict[str, float | int | None]:
    sample_rate, frame, hop = 22050, 2048, 512
    samples = _decode_mono(path, sample_rate=sample_rate)
    if len(samples) < frame:
        raise ValueError(f"audio too short to analyze: {path}")
    count = 1 + (len(samples) - frame) // hop
    windows = np.stack([samples[index * hop : index * hop + frame] for index in range(count)])
    rms = np.sqrt(np.mean(np.square(windows), axis=1) + 1e-12)
    spectrum = np.abs(np.fft.rfft(windows * np.hanning(frame), axis=1))
    frequencies = np.fft.rfftfreq(frame, 1 / sample_rate)
    centroid = (spectrum * frequencies).sum(axis=1) / (spectrum.sum(axis=1) + 1e-9)
    active_rms = rms[rms >= max(1e-4, float(np.percentile(rms, 20)))]
    onset = np.maximum(0, np.diff(rms, prepend=rms[0]))
    onset_threshold = float(onset.mean() + onset.std())
    return {
        "duration_seconds": _duration_seconds(path),
        "analysis_seconds": round(len(samples) / sample_rate, 3),
        "mean_loudness_dbfs": round(float(20 * np.log10(rms.mean() + 1e-12)), 2),
        "dynamic_range_db": round(float(20 * np.log10(np.percentile(active_rms, 90) / (np.percentile(active_rms, 20) + 1e-12))), 2),
        "spectral_centroid_hz": round(float(centroid.mean()), 1),
        "onset_rate_per_second": round(float((onset > onset_threshold).sum() / (len(samples) / sample_rate)), 2),
        "estimated_bpm": _estimate_bpm(onset, sample_rate / hop),
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze BGM and reference-sample audio")
    parser.add_argument("--music-root", type=Path, default=DEFAULT_MUSIC_ROOT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    groups: dict[str, list[Path]] = {}
    for path in sorted(args.music_root.rglob("*.MP3")):
        groups.setdefault(_sha256(path), []).append(path)
    music = []
    for digest, aliases in groups.items():
        canonical = min(aliases, key=lambda item: (len(item.parts), item.name.lower()))
        music.append({"id": f"music.{len(music) + 1:02d}", "path": str(canonical.relative_to(PROJECT_ROOT)).replace("\\", "/"), "aliases": [str(item.relative_to(PROJECT_ROOT)).replace("\\", "/") for item in aliases], "sha256": digest, "features": _features(canonical)})
    samples = {template_id: {"path": value, "features": _features(PROJECT_ROOT / value)} for template_id, value in REFERENCE_VIDEOS.items()}
    payload = {"schema_version": "bgm_audio_analysis/v1", "method": "FFmpeg decode + local waveform analysis; BPM is an estimate, not musical beat-grid truth.", "music": music, "reference_samples": samples}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
