"""Delivery QA gates for main-account semi-auto batches (phase A)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping


def validate_jianying_draft_package(draft_path: Path) -> list[str]:
    errors: list[str] = []
    if not draft_path.is_dir():
        return [f"draft missing: {draft_path}"]
    for name in ("draft_content.json", "draft_meta_info.json", "EDITOR_HANDOFF.md"):
        if not (draft_path / name).is_file():
            errors.append(f"draft missing {name}")
    media = draft_path / "media"
    if not media.is_dir():
        errors.append("draft missing media/")
        return errors
    content_path = draft_path / "draft_content.json"
    if content_path.is_file():
        try:
            content = json.loads(content_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"draft_content.json invalid: {exc}")
            return errors
        materials = content.get("materials") or {}
        for group in materials.values():
            if not isinstance(group, list):
                continue
            for material in group:
                if not isinstance(material, Mapping):
                    continue
                raw = material.get("path")
                if not raw:
                    continue
                path = Path(str(raw))
                if not path.is_file():
                    errors.append(f"offline media: {raw}")
    looks = media / "looks"
    if looks.is_dir() and not (looks / "PROFILE.md").is_file():
        errors.append("media/looks present but PROFILE.md missing")
    return errors


def validate_bgm_envelope(meta: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    fade_in = float(meta.get("bgm_fade_in_seconds", -1))
    fade_out = float(meta.get("bgm_fade_out_seconds", -1))
    if fade_in < 0.25:
        errors.append(f"bgm fade-in too short or missing: {fade_in}")
    if abs(fade_out - 0.5) > 0.05 and fade_out < 0.45:
        errors.append(f"bgm fade-out must be ~0.5s per SOP: {fade_out}")
    return errors


def validate_duration_seconds(duration: float, *, min_s: float = 6.0, max_s: float = 20.0) -> list[str]:
    if duration < min_s or duration > max_s:
        return [f"duration {duration:.2f}s outside {min_s}-{max_s}s"]
    return []


def validate_transition_counts(
    effect_transition_count: int,
    duration_seconds: float,
    *,
    max_under_15: int = 4,
    max_15_30: int = 6,
) -> list[str]:
    if duration_seconds <= 15 and effect_transition_count > max_under_15:
        return [f"effect transitions {effect_transition_count} > {max_under_15} for <=15s"]
    if 15 < duration_seconds <= 30 and effect_transition_count > max_15_30:
        return [f"effect transitions {effect_transition_count} > {max_15_30} for 15-30s"]
    return []


def validate_sfx(payload: Mapping[str, Any]) -> list[str]:
    """SOP: sfx allowed only as sparse transition layer; mute when VO present."""
    errors: list[str] = []
    count = int(payload.get("sfx_event_count", 0))
    duration = float(payload.get("duration_seconds", 0))
    has_vo = bool(payload.get("has_voiceover"))
    if has_vo and count > 0:
        errors.append("transition sfx must be disabled while voiceover is present")
    max_events = 3 if duration <= 15 else 5
    if count > max_events:
        errors.append(f"sfx events {count} exceed cap {max_events} for duration {duration:.1f}s")
    return errors


def validate_post_look(payload: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    if not payload.get("post_look_applied"):
        errors.append("post_look not applied to graded preview base")
    if not payload.get("post_look_profile_id"):
        errors.append("post_look_profile_id missing")
    draft = payload.get("editable_jianying_draft")
    if draft:
        profile_md = Path(str(draft)) / "media" / "looks" / "PROFILE.md"
        if not profile_md.is_file():
            errors.append("draft missing media/looks/PROFILE.md for non-destructive grade")
    return errors


def build_delivery_qa(payload: Mapping[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    errors.extend(validate_duration_seconds(float(payload.get("duration_seconds", 0))))
    errors.extend(validate_bgm_envelope(payload))
    errors.extend(
        validate_transition_counts(
            int(payload.get("effect_transition_count", 0)),
            float(payload.get("duration_seconds", 0)),
        )
    )
    errors.extend(validate_post_look(payload))
    errors.extend(validate_sfx(payload))
    draft = payload.get("editable_jianying_draft")
    if draft:
        errors.extend(validate_jianying_draft_package(Path(str(draft))))
    return {
        "ok": not errors,
        "errors": errors,
        "policy": "phase_a_main_account_semi_auto",
    }
