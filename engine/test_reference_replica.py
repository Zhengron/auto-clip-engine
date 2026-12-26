"""Regression checks for the six declarative reference-replica paths."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from reference_replica import BGM_PROFILES_PATH, COPYSETS_PATH, PARAMETERS_PATH, SEMANTIC_PACKAGES_PATH, STORYBOARD_PATH, VOICE_PROFILES_PATH, _assert_jianying_draft_contract, _assert_overlay_safe, _bundle_draft_media, _compose, _draft_audio_duration_us, _export_jianying_draft, _load, _resolve_semantic_copyset, _resolve_shot_plan_id, _resolve_voiceover, _select_bgm, _set_draft_review_visibility, _storyboard_for, render_overlay, validate_reference_replica_contract


def _expect_value_error(action, expected: str) -> None:
    try:
        action()
    except ValueError as exc:
        if expected not in str(exc):
            raise
    else:
        raise AssertionError(f"expected ValueError containing {expected!r}")


def _test_voiceover_contracts(temporary: Path) -> None:
    voice_profiles = _load(VOICE_PROFILES_PATH)["templates"]
    no_voice, bgm_meta = _resolve_voiceover("ST-01", voice_profiles["ST-01"], temporary, 11.46)
    if no_voice is not None or bgm_meta["mode"] != "bgm_only":
        raise AssertionError("BGM-only templates must not synthesize voiceover")
    st02_voice, st02_meta = _resolve_voiceover("ST-02", voice_profiles["ST-02"], temporary, 11.46)
    if st02_voice is not None or st02_meta["mode"] != "bgm_only":
        raise AssertionError("ST-02 customer-on-camera path must remain BGM-only")
    _expect_value_error(
        lambda: _resolve_voiceover("ST-01", {"mode": "unexpected"}, temporary, 11.46),
        "unsupported audio mode",
    )

    base_profile = dict(voice_profiles["ST-05"])
    _expect_value_error(
        lambda: _resolve_voiceover("ST-05", {**base_profile, "script": ""}, temporary, 11.46),
        "voiceover script is empty",
    )
    _expect_value_error(
        lambda: _resolve_voiceover("ST-05", {**base_profile, "script": "客户在意点"}, temporary, 11.46),
        "voiceover contains forbidden copy",
    )
    synthesis = {
        "provider": "offline",
        "model": "espeak-ng-1.52",
        "voice": "cmn+f3",
        "duration": 9.25,
        "text": base_profile["script"],
        "path": str(temporary / "voiceover.wav"),
    }
    with patch("reference_replica.synthesize_speech", return_value=synthesis):
        voice_path, voice_meta = _resolve_voiceover("ST-05", base_profile, temporary, 11.46)
    if voice_path != temporary / "voiceover.wav" or voice_meta["synthesis"]["duration"] != 9.25 or voice_meta["external_text_sent"]:
        raise AssertionError(f"voiceover resolution contract changed: {voice_meta}")
    with patch("reference_replica.synthesize_speech", return_value={**synthesis, "duration": 11.4}):
        # 显式强制 fail 兜底以断言「超出声明时长远限=硬错误」契约（默认档案为 bgm_only 弹性兜底）
        _expect_value_error(
            lambda: _resolve_voiceover("ST-05", {**base_profile, "max_time_fit_speed": 1.0, "fallback_mode": "fail"}, temporary, 11.46),
            "voiceover exceeds the editable video duration",
        )
    local_fit_profile = {
        **base_profile,
        "provider": "local",
        "endpoint": "http://127.0.0.1:9885/v1/audio/speech",
        "speed": 1.0,
        "max_time_fit_speed": 1.15,
    }
    with patch("reference_replica.synthesize_speech", return_value={**synthesis, "provider": "local", "duration": 12.32}) as synthesize, patch("reference_replica._run") as run, patch("reference_replica._video_duration_seconds", return_value=11.31):
        fitted_path, fitted_meta = _resolve_voiceover("ST-05", local_fit_profile, temporary, 11.46)
    if fitted_path.name != "voiceover_fitted.wav" or fitted_meta["synthesis"]["original_duration"] != 12.32:
        raise AssertionError(f"bounded Qwen time fitting changed: {fitted_meta}")
    if "atempo=" not in " ".join(str(item) for item in run.call_args.args[0]):
        raise AssertionError("bounded Qwen time fitting must use FFmpeg atempo")
    if synthesize.call_args.args[2].endpoint != "http://127.0.0.1:9885/v1/audio/speech":
        raise AssertionError("voice profile endpoint was not forwarded to local TTS")
    edge_profile = {**base_profile, "provider": "edge", "model": "edge-neural-readaloud", "voice": "zh-CN-XiaoxiaoNeural"}
    with patch("reference_replica.synthesize_speech", return_value={**synthesis, "provider": "edge"}):
        edge_path, edge_meta = _resolve_voiceover("ST-05", edge_profile, temporary, 11.46)
    if edge_path.suffix != ".mp3" or not edge_meta["external_text_sent"]:
        raise AssertionError(f"Edge voiceover must declare external text transfer and MP3 media: {edge_meta}")

    overlays = [(temporary / "overlay.png", 0.0, 2.0)]
    base = temporary / "base.mp4"
    music = temporary / "music.mp3"
    output = temporary / "output.mp4"
    with patch("reference_replica._run") as run:
        _compose("ST-01", overlays, base, output, music)
        bgm_command = " ".join(str(item) for item in run.call_args.args[0])
    if "volume=0.24" not in bgm_command or "sidechaincompress" in bgm_command:
        raise AssertionError("BGM-only composition must retain the approved simple mix")
    with patch("reference_replica._run") as run:
        _compose("ST-05", overlays, base, output, music, temporary / "voiceover.wav", base_profile)
        voice_command = " ".join(str(item) for item in run.call_args.args[0])
    for required in ("sidechaincompress", "[audio_out]", "alimiter=limit=0.95"):
        if required not in voice_command:
            raise AssertionError(f"voiceover composition is missing {required}: {voice_command}")


def _test_jianying_handoff_contract(temporary: Path) -> None:
    source = temporary / "source.mp4"
    source.write_bytes(b"source-media")
    media_dir = temporary / "draft" / "media"
    bundled = _bundle_draft_media(source, media_dir, "scene_01.mp4")
    if bundled.read_bytes() != b"source-media" or source.resolve() == bundled:
        raise AssertionError("Jianying media bundling must create a draft-local asset")
    try:
        _bundle_draft_media(temporary / "missing.mp4", media_dir, "missing.mp4")
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("Jianying media bundling must reject missing sources")
    try:
        _bundle_draft_media(source, media_dir, "scene_01.mp4")
    except FileExistsError:
        pass
    else:
        raise AssertionError("Jianying media bundling must reject duplicate target names")
    with patch("reference_replica.os.link", side_effect=OSError("cross-volume")):
        fallback = _bundle_draft_media(source, media_dir, "fallback.mp4")
    if fallback.read_bytes() != source.read_bytes():
        raise AssertionError("Jianying media bundling must fall back to a full copy")

    draft = temporary / "draft"
    for index in range(2, 7):
        (media_dir / f"asset_{index}.bin").write_bytes(bytes([index]))
    tracks = [
        {"name": "01_MAIN_VIDEO_A_EDITABLE", "segments": [{"visible": True}]},
        {"name": "02_TRANSITION_VIDEO_B_EDITABLE", "segments": [{"visible": True, "common_keyframes": [{"property_type": "KFTypeAlpha"}]}, {"visible": True}]},
        {"name": "10_EXACT_LAYOUT_A_EDITABLE", "segments": [{"visible": True}]},
        {"name": "11_NATIVE_TEXT_HIDDEN_01_H1", "segments": [{"visible": True}]},
        {"name": "20_BGM_EDITABLE", "segments": [{"visible": True}]},
        {"name": "90_REFERENCE_RENDER_HIDDEN", "segments": [{"visible": True}]},
    ]
    content = {
        "duration": 3_000_000,
        "tracks": tracks,
        "materials": {"videos": [{"path": str(bundled)}]},
    }
    content_path = draft / "draft_content.json"
    content_path.write_text(json.dumps(content), encoding="utf-8")
    (draft / "draft_meta_info.json").write_text("{}", encoding="utf-8")
    (draft / "autoclip_editable_manifest.json").write_text("{}", encoding="utf-8")
    _set_draft_review_visibility(content_path)
    hidden_content = json.loads(content_path.read_text(encoding="utf-8"))
    visibility = {track["name"]: track["segments"][0]["visible"] for track in hidden_content["tracks"]}
    if visibility["90_REFERENCE_RENDER_HIDDEN"] or visibility["11_NATIVE_TEXT_HIDDEN_01_H1"]:
        raise AssertionError("alternate Jianying tracks must be disabled by default")
    if not visibility["10_EXACT_LAYOUT_A_EDITABLE"]:
        raise AssertionError("exact Jianying layout overlays must be enabled by default")
    _assert_jianying_draft_contract(draft)
    valid_content = json.loads(json.dumps(hidden_content))
    valid_tracks = valid_content["tracks"]
    hidden_content["tracks"][-1]["segments"][0]["visible"] = True
    content_path.write_text(json.dumps(hidden_content), encoding="utf-8")
    try:
        _assert_jianying_draft_contract(draft)
    except ValueError as exc:
        if "disabled by default" not in str(exc):
            raise
    else:
        raise AssertionError("visible flattened preview must fail the Jianying handoff contract")

    def rejected(case: str, changed: dict, expected: str, *, media_count: int = 6) -> None:
        candidate = temporary / case
        candidate.mkdir()
        candidate_media = candidate / "media"
        candidate_media.mkdir()
        for index in range(media_count):
            (candidate_media / f"asset_{index}.bin").write_bytes(bytes([index]))
        candidate_content = json.loads(json.dumps(valid_content))
        candidate_content.update(changed)
        for group in candidate_content.get("materials", {}).values():
            for material in group:
                if material.get("path") == str(bundled):
                    material["path"] = str(candidate_media / "asset_0.bin")
        (candidate / "draft_content.json").write_text(json.dumps(candidate_content), encoding="utf-8")
        (candidate / "draft_meta_info.json").write_text("{}", encoding="utf-8")
        (candidate / "autoclip_editable_manifest.json").write_text("{}", encoding="utf-8")
        try:
            _assert_jianying_draft_contract(candidate)
        except ValueError as exc:
            if expected not in str(exc):
                raise
        else:
            raise AssertionError(f"Jianying contract must reject {case}")

    incomplete = temporary / "incomplete"
    incomplete.mkdir()
    try:
        _assert_jianying_draft_contract(incomplete)
    except ValueError as exc:
        if "incomplete" not in str(exc):
            raise
    else:
        raise AssertionError("Jianying contract must reject incomplete drafts")
    rejected("invalid_duration", {"duration": 0}, "invalid duration")
    rejected("missing_preview", {"tracks": [track for track in valid_tracks if track["name"] != "90_REFERENCE_RENDER_HIDDEN"]}, "reference preview")
    rejected("missing_scenes", {"tracks": [track for track in valid_tracks if not track["name"].startswith("02_TRANSITION_VIDEO_B")]}, "source-scene clips")
    no_keyframes = json.loads(json.dumps(valid_tracks))
    for track in no_keyframes:
        for segment in track["segments"]:
            segment.pop("common_keyframes", None)
    rejected("missing_crossfade", {"tracks": no_keyframes}, "crossfade keyframes")
    rejected("missing_layout", {"tracks": [track for track in valid_tracks if not track["name"].startswith("10_EXACT_LAYOUT_")]}, "overlay tracks")
    rejected("missing_audio", {"tracks": [track for track in valid_tracks if track["name"] != "20_BGM_EDITABLE"]}, "BGM or text")
    rejected("missing_media", {}, "not self-contained", media_count=5)
    rejected("external_media", {"materials": {"videos": [{"path": str(source)}]}}, "outside its handoff")


def _test_jianying_handoff_export_boundaries(temporary: Path) -> None:
    parameters = _load(PARAMETERS_PATH)
    copysets = _load(COPYSETS_PATH)
    semantics = _load(SEMANTIC_PACKAGES_PATH)
    profiles = _load(BGM_PROFILES_PATH)
    template = parameters["templates"]["ST-01"]
    copyset = _resolve_semantic_copyset("ST-01", copysets["templates"]["ST-01"], semantics)
    copyset["copy"]["H1"] = ""
    storyboard, _ = _storyboard_for("company_environment_4", selection_seed=20260730)
    timeline = [(0.0, 1.5), (1.5, 3.2), (3.2, 4.5), (4.3, 6.0)]
    overlay = temporary / "boundary_overlay.png"
    Image.new("RGBA", (1080, 1920), (0, 0, 0, 0)).save(overlay)
    overlays = [(overlay, 0.0, 1.0), (overlay, 0.0, 1.0), (overlay, 0.0, 1.0), (overlay, 1.0, 2.0), (overlay, 2.0, 2.0)]
    music, _ = _select_bgm("ST-01", copyset, profiles)
    rendered_output = (STORYBOARD_PATH.parent / str(storyboard[0]["media"])).resolve()
    draft = _export_jianying_draft(temporary / "boundary_export", "ST-01", template, copyset, storyboard, timeline, overlays, music, None, {"mode": "bgm_only"}, rendered_output)
    _assert_jianying_draft_contract(draft)
    voiced_draft = _export_jianying_draft(
        temporary / "boundary_export_voice",
        "ST-01",
        template,
        copyset,
        storyboard,
        timeline,
        overlays,
        music,
        music,
        {"mode": "voiceover", "voice_volume": 1.2, "bgm_volume": 0.11},
        rendered_output,
    )
    _assert_jianying_draft_contract(voiced_draft)
    voiced_content = _load(voiced_draft / "draft_content.json")
    if "21_VOICEOVER_EDITABLE" not in {track.get("name") for track in voiced_content["tracks"]}:
        raise AssertionError("voiced Jianying draft must expose an independent editable voice track")


def main() -> int:
    validate_reference_replica_contract()
    validate_reference_replica_contract(VOICE_PROFILES_PATH.with_name("reference_replica_voice_profiles_edge_demo_v1.json"))
    validate_reference_replica_contract(VOICE_PROFILES_PATH.with_name("reference_replica_voice_profiles_qwen_local_v1.json"))
    if _draft_audio_duration_us(9.262494, 1_000_000) != 9_262_000:
        raise AssertionError("Jianying audio duration must floor to media millisecond precision")
    parameters = _load(PARAMETERS_PATH)
    copysets = _load(COPYSETS_PATH)
    semantic_catalog = _load(SEMANTIC_PACKAGES_PATH)
    bgm_profiles = _load(BGM_PROFILES_PATH)
    voice_profiles = _load(VOICE_PROFILES_PATH)
    with tempfile.TemporaryDirectory(prefix="reference_voice_contract_") as temporary:
        temporary_path = Path(temporary)
        _test_voiceover_contracts(temporary_path)
        invalid_profiles = json.loads(json.dumps(voice_profiles, ensure_ascii=False))
        invalid_profiles["templates"]["ST-02"]["mode"] = "voiceover"
        invalid_profile_path = temporary_path / "invalid_voice_profiles.json"
        invalid_profile_path.write_text(json.dumps(invalid_profiles, ensure_ascii=False), encoding="utf-8")
        _expect_value_error(
            lambda: validate_reference_replica_contract(invalid_profile_path),
            "reviewed reference voiceover set changed without approval",
        )
    copysets = {**copysets, "templates": {template_id: _resolve_semantic_copyset(template_id, copyset, semantic_catalog) for template_id, copyset in copysets["templates"].items()}}
    if len(copysets["templates"]) != 6:
        raise AssertionError("expected exactly six reviewed visual reproduction templates")
    voiced = {template_id for template_id, profile in voice_profiles["templates"].items() if profile["mode"] == "voiceover"}
    if voiced != {"ST-05"} or any(voice_profiles["templates"][template_id]["mode"] != "bgm_only" for template_id in set(copysets["templates"]) - voiced):
        raise AssertionError("only ST-05 may receive voiceover in this reviewed batch")
    for template_id, template in parameters["templates"].items():
        playback_frame = Path(str(template["reference"].get("playback_frame", "")))
        if not playback_frame or not (PARAMETERS_PATH.parents[3] / playback_frame).is_file():
            raise AssertionError(f"{template_id} must retain a fixed approved reference playback frame")
    st01 = copysets["templates"]["ST-01"]
    st01_layers = st01["layer_overrides"]
    if st01_layers["H1"]["font_size_px"] != 68 or st01_layers["H1"]["faux_bold_px"] != 3:
        raise AssertionError("ST-01 H1 must retain its measured breathing room and heavy weight")
    if st01_layers["H2"]["fill"] != "#FFFFFF" or len(st01_layers["H2"]["stroke"]) != 2:
        raise AssertionError("ST-01 H2 must be white with red inner and black outer outlines")
    if [st01["align"][layer_id] for layer_id in ("F1", "F2")] != ["center", "right"]:
        raise AssertionError("ST-01 middle rows must remain center then right aligned")
    if [st01_layers[layer_id]["font_size_px"] for layer_id in ("F1", "F2", "R")] != [82, 84, 86] or st01_layers["F2"]["fill"] != "#FFF2A2":
        raise AssertionError("ST-01 middle rows must retain their source-scale type sizes")
    st02_layers = copysets["templates"]["ST-02"]["layer_overrides"]
    if any(st02_layers[layer_id]["font_file"] != "font_song.ttf" for layer_id in ("H1", "H2", "S")):
        raise AssertionError("ST-02 must use its reviewed Song typeface for both header and subtitle")
    if any(st02_layers[layer_id].get("weight_stroke_px") != 4 for layer_id in ("H1", "H2")):
        raise AssertionError("ST-02 must use solid declarative Song bold treatment")
    # 「审核定稿文案」契约断言在源 copyset（语义解析前）；解析后的变体只校验碰撞规则。
    st02_source = _load(COPYSETS_PATH)["templates"]["ST-02"]
    if st02_source["copy"]["H2"] != "拍摄剪辑策划全包含":
        raise AssertionError("ST-02 H2 must retain its owner-reviewed information-rich copy")
    if st02_source["state_copy"]["equipment_explain"]["S"] != "按企业情况定制内容":
        raise AssertionError("ST-02 equipment explanation must not repeat the fixed H2 service-scope header")
    if copysets["templates"]["ST-02"]["state_copy"]["equipment_explain"]["S"] == copysets["templates"]["ST-02"]["copy"]["H2"]:
        raise AssertionError("ST-02 must reject repeated top-header and middle-slot copy")
    if st02_layers["S"]["y"] != 1110:
        raise AssertionError("ST-02 subtitle must retain its owner-reviewed lower placement")
    st03 = copysets["templates"]["ST-03"]
    st03_layers = st03["layer_overrides"]
    if [st03["align"][layer_id] for layer_id in ("H1", "H2")] != ["center", "center"]:
        raise AssertionError("ST-03 two-line header must remain centered")
    if any(st03_layers[layer_id]["font_file"] != "font_song.ttf" or st03_layers[layer_id].get("weight_stroke_px") != 4 for layer_id in ("H1", "H2")):
        raise AssertionError("ST-03 headers must remain large bold Song type")
    if st03_layers["B"]["fill"] != "#FFFFFF" or [item["color"] for item in st03_layers["B"]["stroke"]] != ["#D91924", "#111111"]:
        raise AssertionError("ST-03 benefit must remain white with red inner and black outer outlines")
    if st03_layers["B"]["font_file"] != "font_song.ttf" or st03_layers["B"]["faux_bold_px"] != 0:
        raise AssertionError("ST-03 benefit must remain regular Song type")
    if st03_layers["CTA"]["y"] - (st03_layers["B"]["y"] + st03_layers["B"]["h"]) > 20:
        raise AssertionError("ST-03 CTA must sit immediately below the benefit")
    if (st03_layers["H1"]["font_size_px"], st03_layers["H2"]["font_size_px"], st03_layers["H1"]["y"], st03_layers["H2"]["y"]) != (100, 78, 110, 254):
        raise AssertionError("ST-03 must retain its approved V6 lower larger second header")
    st04 = copysets["templates"]["ST-04"]
    st04_layers = st04["layer_overrides"]
    if any(st04["align"][layer_id] != "center" for layer_id in ("H1", "H2", "H3", "H4")):
        raise AssertionError("ST-04 four-line header must remain centered")
    if any(st04_layers[layer_id]["font_file"] != "font_hei.ttf" or st04_layers[layer_id]["faux_bold_px"] != 4 for layer_id in ("H1", "H2", "H3", "H4")):
        raise AssertionError("ST-04 must retain its large heavy SimHei stack")
    if [segment["fill"] for segment in st04_layers["H1"]["segments"]] != ["#FFE000", "#FFFFFF"] or not st04_layers["H1"]["background_fit_text"]:
        raise AssertionError("ST-04 H1 must retain its yellow-white fitted band treatment")
    if st04_layers["H2"]["fill"] != "#FFFFFF" or st04_layers["H2"]["stroke"][0]["color"] != "#D91924":
        raise AssertionError("ST-04 H2 must remain white with red outline")
    if st04_layers["H3"]["fill"] != "#4D1A87" or st04_layers["H3"]["background"]["color"] != "#FFFFFF":
        raise AssertionError("ST-04 H3 must retain its purple-on-white contrast treatment")
    if (st04_layers["H1"]["y"], st04_layers["H2"]["y"], st04_layers["H3"]["y"], st04_layers["H4"]["y"]) != (199, 294, 384, 470):
        raise AssertionError("ST-04 must retain the approved lower stack with slightly tighter line spacing")
    st05 = copysets["templates"]["ST-05"]
    st05_layers = st05["layer_overrides"]
    if any(st05["align"][layer_id] != "center" for layer_id in ("H1", "H2", "H3", "P")):
        raise AssertionError("ST-05 news headline and proof strip must remain centered")
    if any(st05_layers[layer_id]["font_file"] != "font_song.ttf" for layer_id in ("H1", "H2", "H3", "T", "P")):
        raise AssertionError("ST-05 must use Song type for all visible news layers")
    if any(st05_layers[layer_id].get("weight_stroke_px", 0) < 2 for layer_id in ("H1", "H2", "H3", "T", "P")):
        raise AssertionError("ST-05 must retain solid declarative Song bold treatment")
    if not st05_layers["H2"]["background_fit_text"] or not st05_layers["H3"]["background_fit_text"]:
        raise AssertionError("ST-05 H2/H3 bands must fit their copy")
    stamp = st05["persistent_layers"]
    if len(stamp) != 1 or stamp[0]["id"] != "N" or st05["copy"]["N"] != "近日":
        raise AssertionError("ST-05 must retain its persistent news stamp")
    if (st05_layers["H1"]["y"], st05_layers["H1"]["font_size_px"], st05_layers["H2"]["font_size_px"], st05_layers["H2"]["y"], st05_layers["H3"]["y"]) != (124, 84, 64, 230, 334):
        raise AssertionError("ST-05 must retain its approved V5 headline scale and expanded three-line spacing")
    if st05["copy"]["P"] != "某建材厂老板：试了一个月，来了十几个精准客户" or st05["persistent_layers"][0]["y"] != 940 or st05["persistent_layers"][0]["weight_stroke_px"] != 5:
        raise AssertionError("ST-05 must resolve its source-traceable customer statement and lower bold news tag")
    if (st05_layers["P"]["font_size_px"], st05_layers["P"]["line_break_after"], st05_layers["P"]["line_gap_px"], st05_layers["P"]["y"], st05_layers["P"]["h"]) != (43, "某建材厂老板：", 8, 1180, 128):
        raise AssertionError("ST-05 customer quote must use the reviewed larger two-line centered conversion layout")
    if st05.get("hidden_layers") != ["T"]:
        raise AssertionError("ST-05 must hide the deleted mid-screen shooting label declaratively")
    st06 = copysets["templates"]["ST-06"]
    st06_layers = st06["layer_overrides"]
    if any(st06["align"][layer_id] != "center" for layer_id in ("H1", "H2", "H3", "H4")):
        raise AssertionError("ST-06 four-line header must remain centered")
    if any(st06_layers[layer_id]["font_file"] != "font_hei.ttf" or st06_layers[layer_id]["faux_bold_px"] != 4 for layer_id in ("H1", "H2", "H3", "H4")):
        raise AssertionError("ST-06 must retain large heavy SimHei headlines")
    if not st06_layers["H3"]["background_fit_text"] or st06_layers["H3"]["background"]["color"] != "#B7192F":
        raise AssertionError("ST-06 H3 must use a fitted reference-red background")
    if st06_layers["H4"]["fill"] != "#FFFFFF" or [item["color"] for item in st06_layers["H4"]["stroke"]] != ["#B7192F", "#111111"]:
        raise AssertionError("ST-06 H4 must remain white with deep-red and black outlines")
    if (st06_layers["T"]["y"], st06_layers["T"]["font_size_px"], st06["copy"]["T"]) != (920, 68, "近日"):
        raise AssertionError("ST-06 middle tag must retain its approved enlarged centered news treatment")
    for template_id in ("ST-01", "ST-02", "ST-03", "ST-04", "ST-05", "ST-06"):
        semantic = copysets["templates"][template_id]["semantic_manifest"]
        if not semantic["copy_atoms"] or semantic["forbidden_claim_intents"] != ["customer_feedback", "delivery_result"]:
            raise AssertionError(f"{template_id} must retain its traceable semantic package and evidence boundary")
        if any(atom["theme"] not in set(semantic["allowed_atom_themes"]) for atom in semantic["copy_atoms"]):
            raise AssertionError(f"{template_id} semantic package mixes incompatible themes")
        if not {"company_environment", "customer_site_context", "on_site_shooting"}.issubset(semantic["allowed_visual_intents"]):
            raise AssertionError(f"{template_id} semantic package must name the usable raw-footage intents")
    expected_bgm_profiles = {"ST-01": "business_process", "ST-02": "spoken_explainer", "ST-03": "price_conversion", "ST-04": "price_impact", "ST-05": "customer_quote", "ST-06": "format_showcase"}
    for template_id, profile_id in expected_bgm_profiles.items():
        music, selection = _select_bgm(template_id, copysets["templates"][template_id], bgm_profiles)
        if selection["profile_id"] != profile_id or not music.is_file() or Path(selection["selected"]["path"]).name in selection["avoid"]:
            raise AssertionError(f"{template_id} BGM selection must remain declarative and authorized")
    for plan_id in ("company_environment_4", "customer_process_4", "company_capability_4"):
        storyboard, plan = _storyboard_for(plan_id, selection_seed=101)
        repeat, _ = _storyboard_for(plan_id, selection_seed=101)
        if len(storyboard) != 4 or "company_environment" not in {beat["intent"] for beat in storyboard}:
            raise AssertionError(f"{plan_id} must retain four distinct shots including company environment")
        if storyboard != repeat or len({beat["media"] for beat in storyboard}) != 4:
            raise AssertionError(f"{plan_id} footage selection must be seed-reproducible and non-repeating")
        if plan["transition"] != {"type": "fade", "duration_seconds": 0.18}:
            raise AssertionError(f"{plan_id} must retain its declared transition")
        for beat in storyboard:
            if beat["intent"] in {"customer_site_context", "on_site_shooting", "customer_site_follow_up"} and not any(pool_name in beat["media"] for pool_name in ("customer_site_selective", "customer_site_blurred")):
                raise AssertionError(f"{plan_id} selected an unprotected customer-site clip")
            if beat["trim_start_seconds"] + beat["duration_seconds"] > beat["source_duration_seconds"]:
                raise AssertionError(f"{plan_id} selected an out-of-range source trim")
    auto_plan = _resolve_shot_plan_id("auto", 101)
    if auto_plan not in {"company_environment_4", "customer_process_4", "company_capability_4"} or _resolve_shot_plan_id("auto", 101) != auto_plan:
        raise AssertionError("automatic shot-plan selection must be declared and reproducible from the recorded seed")
    _expect_value_error(lambda: _resolve_shot_plan_id("unknown_plan", 101), "unknown reference replica shot plan")
    variation, _ = _storyboard_for("company_environment_4", selection_seed=102)
    if [beat["media"] for beat in variation] == [beat["media"] for beat in _storyboard_for("company_environment_4", selection_seed=101)[0]]:
        raise AssertionError("different footage seeds must create a materially different source selection")
    batch_used: dict[str, set[str]] = {}
    first_batch, _ = _storyboard_for("company_environment_4", selection_seed=201, batch_used_by_pool=batch_used)
    second_batch, _ = _storyboard_for("company_environment_4", selection_seed=202, batch_used_by_pool=batch_used)
    first_by_pool = {beat["asset_pool"]: beat["media"] for beat in first_batch}
    second_by_pool = {beat["asset_pool"]: beat["media"] for beat in second_batch}
    if any(first_by_pool[pool] == second_by_pool[pool] for pool in first_by_pool):
        raise AssertionError("batch selection must avoid reusing an intent-pool source while alternatives exist")
    with tempfile.TemporaryDirectory() as directory:
        temporary = Path(directory)
        _test_jianying_handoff_contract(temporary)
        _test_jianying_handoff_export_boundaries(temporary)
        for template_id, copyset in copysets["templates"].items():
            template = parameters["templates"][template_id]
            overlay = render_overlay(template, copyset, copyset["states"][0], 0, temporary / f"{template_id}.png")
            _assert_overlay_safe(overlay, parameters)
            with Image.open(overlay) as image:
                if image.size != (1080, 1920) or image.convert("RGBA").getchannel("A").getbbox() is None:
                    raise AssertionError(f"{template_id} overlay did not render visible pixels")
    print("reference_replica: six source-backed overlays passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
