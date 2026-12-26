"""通用剪映草稿导出（P2-1）：任意客户成片 → 可编辑剪映工程。

与 reference_replica 的模板绑定草稿不同，本导出器只消费「素材片段 + 叠层 +
BGM + 文案占位」，不依赖任何客户模板——通用于任意客户档案。

轨道约定（与剪辑师精剪工作流一致）：
  01_MAIN_VIDEO_A_EDITABLE / 02_TRANSITION_VIDEO_B_EDITABLE  源片段 A/B 交替 + 交叉淡化关键帧
  10_EXACT_LAYOUT_*_EDITABLE                                 精确排版 PNG 层
  11_NATIVE_TEXT_HIDDEN_*                                    默认关闭的剪映原生文字占位
  20_BGM_EDITABLE / 21_VOICEOVER_EDITABLE / 30_SFX_EDITABLE  独立音轨
  90_REFERENCE_RENDER_HIDDEN                                 默认关闭的成片对照轨
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from reference_replica import (
    _bundle_draft_media,
    _load_jianying_api,
    _set_draft_review_visibility,
    _video_duration_seconds,
    _write_editor_handoff,
)

W, H = 1080, 1920
FPS = 30


def _assert_generic_draft_contract(draft_path: Path) -> None:
    """结构门禁：草稿必须自包含、可编辑、引用不越界。"""
    content_path = draft_path / "draft_content.json"
    meta_path = draft_path / "draft_meta_info.json"
    handoff_path = draft_path / "autoclip_editable_manifest.json"
    if not content_path.is_file() or not meta_path.is_file() or not handoff_path.is_file():
        raise ValueError(f"incomplete generic Jianying draft export: {draft_path}")
    payload = json.loads(content_path.read_text(encoding="utf-8-sig"))
    tracks = payload.get("tracks", [])
    names = {str(track.get("name", "")) for track in tracks}
    for required in ("01_MAIN_VIDEO_A_EDITABLE", "02_TRANSITION_VIDEO_B_EDITABLE", "20_BGM_EDITABLE"):
        if required not in names:
            raise ValueError(f"Jianying draft misses editable track: {required}")
    if not any(str(name).startswith("10_EXACT_LAYOUT_") for name in names):
        raise ValueError("Jianying draft misses exact layout overlay tracks")
    media_dir = draft_path / "media"
    if not media_dir.is_dir() or not any(media_dir.iterdir()):
        raise ValueError(f"Jianying draft is not self-contained: {draft_path}")


def _clamped_audio_duration(packaged: Path, total_duration: float, api: Mapping[str, Any]) -> int:
    """音轨时长钳制到素材实际时长（避免超出报错）。"""
    actual = _video_duration_seconds(packaged)
    return round(min(total_duration, actual) * api["SEC"])


def export_editable_draft(
    output_dir: str | Path,
    *,
    client_id: str,
    package_id: str,
    scene_clips: Sequence[tuple[Path, float, float]],   # (源文件, trim_start, duration)
    overlays: Sequence[tuple[Path, float, float]],      # (PNG, start, end)
    bgm: Path,
    total_duration: float,
    transition_duration: float = 0.3,
    sfx: Path | None = None,
    rendered_output: Path | None = None,
    native_texts: Sequence[Mapping[str, Any]] | None = None,  # [{text,start,end}]
    voiceover: Path | None = None,
) -> Path:
    """导出任意客户的自包含剪映精剪草稿。"""
    api = _load_jianying_api()
    output_dir = Path(output_dir)
    drafts_root = output_dir / "jianying_editable_drafts"
    drafts_root.mkdir(parents=True, exist_ok=True)
    draft_name = f"{client_id}_{package_id}_editable_review"
    folder = api["DraftFolder"](str(drafts_root))
    draft = folder.create_draft(draft_name, W, H, fps=FPS, allow_replace=False)
    draft_path = drafts_root / draft_name
    media_dir = draft_path / "media"
    track_spec, track_type = api["TrackSpec"], api["TrackType"]
    video_segment, audio_segment = api["VideoSegment"], api["AudioSegment"]
    timerange = api["Timerange"]
    sec = api["SEC"]

    source_track_a = draft.append_track(track_spec(track_type.video, "01_MAIN_VIDEO_A_EDITABLE"))
    source_track_b = draft.append_track(track_spec(track_type.video, "02_TRANSITION_VIDEO_B_EDITABLE"))
    source_tracks: list[str] = []
    transition_keyframes: list[dict[str, Any]] = []
    scene_interval = float(scene_clips[0][2]) - transition_duration  # 每镜净时长
    for index, (source, trim_start, duration) in enumerate(scene_clips, start=1):
        packaged = _bundle_draft_media(source, media_dir, f"scene_{index:02d}{source.suffix.lower()}")
        start = (index - 1) * scene_interval
        end = min(start + duration, total_duration)
        track = source_track_a if index % 2 else source_track_b
        segment = video_segment(
            str(packaged),
            timerange(round(start * sec), round((end - start) * sec)),
            source_timerange=timerange(round(trim_start * sec), round((end - start) * sec)),
            volume=0.0,
        )
        if index % 2 == 0 and transition_duration > 0:
            segment.add_keyframe(api["KeyframeProperty"].alpha, 0, 0.0)
            segment.add_keyframe(api["KeyframeProperty"].alpha, round(transition_duration * sec), 1.0)
            transition_keyframes.append({"scene_index": index, "fade_in_seconds": transition_duration})
        draft.add_segment(segment, track)
        source_tracks.append(str(packaged))

    overlay_tracks: list[str] = []
    for index, (overlay, start, end) in enumerate(overlays, 1):
        if index == 1:
            track = draft.append_track(track_spec(track_type.video, "10_EXACT_LAYOUT_A_EDITABLE"))
        elif index == 2:
            track = draft.append_track(track_spec(track_type.video, "10_EXACT_LAYOUT_B_EDITABLE"))
        else:
            track = draft.append_track(track_spec(track_type.video, f"10_EXACT_LAYOUT_{index}_EDITABLE"))
        overlay_tracks.append(f"10_EXACT_LAYOUT_{'A' if index == 1 else 'B' if index == 2 else index}_EDITABLE")
        packaged = _bundle_draft_media(overlay, media_dir, f"layout_{index:02d}.png")
        duration = max(0.05, end - start)
        draft.add_segment(
            video_segment(str(packaged), timerange(round(start * sec), round(duration * sec)), volume=0.0),
            track,
        )

    text_track_names: list[str] = []
    for index, text_spec in enumerate(native_texts or [], 1):
        track_name = f"11_NATIVE_TEXT_HIDDEN_{index:02d}"
        track = draft.append_track(track_spec(track_type.text, track_name))
        text_track_names.append(track_name)
        from pyJianYingDraft import TextBackground, TextBorder, TextSegment, TextStyle

        start, end = float(text_spec["start"]), float(text_spec["end"])
        style = TextStyle(size=72.0, bold=True, color=(1.0, 1.0, 1.0), align=1)
        segment = TextSegment(
            str(text_spec.get("text", "")),
            timerange(round(start * sec), round(max(0.05, end - start) * sec)),
            style=style,
            border=TextBorder(color=(0.0, 0.0, 0.0), width=8.0),
            background=TextBackground(color="#000000", alpha=0.0),
        )
        draft.add_segment(segment, track)

    packaged_bgm = _bundle_draft_media(bgm, media_dir, f"bgm{bgm.suffix.lower()}")
    bgm_track = draft.append_track(track_spec(track_type.audio, "20_BGM_EDITABLE"))
    draft.add_segment(
        audio_segment(str(packaged_bgm), timerange(0, _clamped_audio_duration(packaged_bgm, total_duration, api)), volume=0.6),
        bgm_track,
    )
    packaged_voice = None
    if voiceover is not None:
        packaged_voice = _bundle_draft_media(voiceover, media_dir, f"voiceover{voiceover.suffix.lower()}")
        voice_track = draft.append_track(track_spec(track_type.audio, "21_VOICEOVER_EDITABLE"))
        draft.add_segment(
            audio_segment(str(packaged_voice), timerange(0, _clamped_audio_duration(packaged_voice, total_duration, api)), volume=1.0),
            voice_track,
        )
    packaged_sfx = None
    if sfx is not None:
        packaged_sfx = _bundle_draft_media(sfx, media_dir, f"sfx{sfx.suffix.lower()}")
        sfx_track = draft.append_track(track_spec(track_type.audio, "30_SFX_EDITABLE"))
        draft.add_segment(
            audio_segment(str(packaged_sfx), timerange(0, _clamped_audio_duration(packaged_sfx, total_duration, api)), volume=1.0),
            sfx_track,
        )

    packaged_ref = None
    if rendered_output is not None:
        packaged_ref = _bundle_draft_media(rendered_output, media_dir, f"reference_render{rendered_output.suffix.lower()}")
        preview_track = draft.append_track(track_spec(track_type.video, "90_REFERENCE_RENDER_HIDDEN"))
        draft.add_segment(
            video_segment(str(packaged_ref), timerange(0, round(total_duration * sec)), volume=0.0),
            preview_track,
        )

    draft.save()
    _set_draft_review_visibility(draft_path / "draft_content.json")
    _write_editor_handoff(draft_path)
    (draft_path / "autoclip_editable_manifest.json").write_text(
        json.dumps(
            {
                "purpose": "通用精剪草稿：默认显示可编辑源视频与精确排版叠加层，不依赖扁平成片播放。",
                "client_id": client_id,
                "package_id": package_id,
                "raw_scene_sources": source_tracks,
                "exact_layout_overlays": overlay_tracks,
                "native_text_tracks": text_track_names,
                "bgm": str(packaged_bgm),
                "sfx": str(packaged_sfx) if packaged_sfx else None,
                "voiceover": str(packaged_voice) if packaged_voice else None,
                "reference_render": str(packaged_ref) if packaged_ref else None,
                "total_duration_seconds": total_duration,
                "transition_keyframes": transition_keyframes,
                "review_workflow": [
                    "01_MAIN_VIDEO_A_EDITABLE 与 02_TRANSITION_VIDEO_B_EDITABLE：调整分镜顺序、裁切点和转场重叠。",
                    "10_EXACT_LAYOUT_*_EDITABLE：精确排版 PNG，可调整位置、缩放、时长或替换。",
                    "修改文字内容时，先隐藏对应 10_EXACT_LAYOUT 片段，再启用 11_NATIVE_TEXT_HIDDEN 文字片段精修。",
                    "20_BGM_EDITABLE / 21_VOICEOVER_EDITABLE / 30_SFX_EDITABLE：独立音轨，可调音量与起止。",
                    "90_REFERENCE_RENDER_HIDDEN 只用于对照，不作为最终精剪主轨。",
                ],
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    _assert_generic_draft_contract(draft_path)
    return draft_path
