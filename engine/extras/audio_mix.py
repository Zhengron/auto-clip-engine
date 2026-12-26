"""Shared BGM envelope helpers for all compose paths (replica + assemble)."""
from __future__ import annotations

from typing import Any

# SOP defaults aligned with reference_replica / editing brief.
BGM_FADE_IN_SECONDS = 0.4
BGM_FADE_OUT_SECONDS = 0.5


def bgm_fade_durations(
    duration: float,
    *,
    fade_in: float = BGM_FADE_IN_SECONDS,
    fade_out: float = BGM_FADE_OUT_SECONDS,
) -> tuple[float, float, float]:
    """Return (fade_in, fade_out, fade_out_start) clamped to clip length."""
    duration = max(0.05, float(duration))
    fi = min(float(fade_in), max(0.05, duration / 4))
    fo = min(float(fade_out), max(0.05, duration / 3))
    # Keep a tiny mid plateau when clip is very short.
    if fi + fo > duration * 0.9:
        scale = (duration * 0.9) / max(fi + fo, 1e-6)
        fi *= scale
        fo *= scale
    fo_start = max(0.0, duration - fo)
    return round(fi, 3), round(fo, 3), round(fo_start, 3)


def bgm_afade_filter(
    duration: float,
    volume: float | None = None,
    *,
    fade_in: float = BGM_FADE_IN_SECONDS,
    fade_out: float = BGM_FADE_OUT_SECONDS,
    prefix: str = "",
) -> str:
    """FFmpeg audio filter: optional volume + fade-in + fade-out.

    ``prefix`` is prepended (e.g. loudnorm chain already applied) without trailing comma.
    """
    fi, fo, fo_start = bgm_fade_durations(duration, fade_in=fade_in, fade_out=fade_out)
    parts: list[str] = []
    if prefix:
        parts.append(prefix.rstrip(","))
    if volume is not None:
        parts.append(f"volume={float(volume):.3f}")
    parts.append(f"afade=t=in:st=0:d={fi:.3f}")
    parts.append(f"afade=t=out:st={fo_start:.3f}:d={fo:.3f}")
    return ",".join(parts)


def bgm_envelope_meta(
    duration: float,
    *,
    fade_in: float = BGM_FADE_IN_SECONDS,
    fade_out: float = BGM_FADE_OUT_SECONDS,
) -> dict[str, Any]:
    fi, fo, fo_start = bgm_fade_durations(duration, fade_in=fade_in, fade_out=fade_out)
    return {
        "bgm_fade_in_seconds": fi,
        "bgm_fade_out_seconds": fo,
        "bgm_fade_out_start": fo_start,
    }
