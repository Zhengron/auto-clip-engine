import json
import logging
from app.gateway.router import AIGateway, LLMTask

logger = logging.getLogger(__name__)

SOP_EXTRACTION_PROMPT = """You are a professional video production SOP analyst. Given a brand guideline document, extract structured production rules.

Return ONLY valid JSON in this format:
{
  "summary": "one-line summary of the brand style",
  "rules": {
    "clip": [
      {"rule_key": "max_scene_duration", "rule_value": "3-5", "description": "Maximum seconds per shot"},
      {"rule_key": "transition_style", "rule_value": "smooth", "description": "Transition type between shots"},
      {"rule_key": "pace", "rule_value": "fast", "description": "Overall editing rhythm"}
    ],
    "subtitle": [
      {"rule_key": "font", "rule_value": "PingFang SC Bold", "description": "Subtitle font"},
      {"rule_key": "font_size", "rule_value": "48", "description": "Subtitle font size"},
      {"rule_key": "color", "rule_value": "#FFFFFF", "description": "Subtitle color"},
      {"rule_key": "position", "rule_value": "bottom-center", "description": "Subtitle position"}
    ],
    "audio": [
      {"rule_key": "bgm_style", "rule_value": "upbeat electronic", "description": "Background music style"},
      {"rule_key": "bgm_volume", "rule_value": "0.3", "description": "BGM volume relative to voice"}
    ],
    "output": [
      {"rule_key": "resolution", "rule_value": "1080x1920", "description": "Output resolution"},
      {"rule_key": "has_opening", "rule_value": "true", "description": "Include opening title"},
      {"rule_key": "has_ending", "rule_value": "true", "description": "Include ending logo card"}
    ]
  }
}

If the document doesn't specify something, use reasonable defaults for short video (Douyin/TikTok) production. Keep values simple — short strings, simple numbers, no nested objects."""


async def extract_sop_from_document(document_text: str, gateway: AIGateway | None = None) -> dict:
    """Extract structured SOP rules from a brand guideline document using AI."""
    if gateway is None:
        gateway = AIGateway()

    prompt = f"{SOP_EXTRACTION_PROMPT}\n\nBrand guideline document:\n{document_text[:8000]}"

    try:
        result = await gateway.llm_chat(
            task=LLMTask.SOP_EXTRACT,
            messages=[
                {"role": "system", "content": "You are a video production SOP extraction specialist. Return ONLY valid JSON."},
                {"role": "user", "content": prompt},
            ],
            max_tokens=4096,
            temperature=0.3,
        )
        content = result.content
        if "```" in content:
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
        content = content.strip()
        return json.loads(content)
    except Exception as e:
        logger.error(f"SOP extraction failed: {e}")
        return _default_sop_rules()


VIDEO_ANALYSIS_PROMPT = """You are a professional video production analyst. Given raw technical analysis data extracted from a reference (finished) short video, synthesize a structured production recipe.

The reference video is a Douyin/TikTok short video. Based on the raw data provided, produce a recipe that can be applied to new footage to produce videos in the same style.

Return ONLY valid JSON in this format:
{
  "summary": "one-line description of the reference video's style and structure",
  "category": "detected content category (美食/服饰/3C数码/教育/美妆/公司宣传/通用)",
  "rules": {
    "clip": [
      {"rule_key": "total_duration", "rule_value": "30", "description": "Target total video duration in seconds"},
      {"rule_key": "shot_count", "rule_value": "15", "description": "Typical number of shots"},
      {"rule_key": "avg_shot_duration", "rule_value": "2.0", "description": "Average duration per shot in seconds"},
      {"rule_key": "min_shot_duration", "rule_value": "0.8", "description": "Minimum shot duration"},
      {"rule_key": "max_shot_duration", "rule_value": "3.5", "description": "Maximum shot duration"},
      {"rule_key": "pace", "rule_value": "fast", "description": "Overall editing rhythm: slow/medium/fast"},
      {"rule_key": "transition_style", "rule_value": "cut", "description": "Transition type between shots"}
    ],
    "subtitle": [
      {"rule_key": "font", "rule_value": "PingFang SC Bold", "description": "Subtitle font family"},
      {"rule_key": "font_size", "rule_value": "48", "description": "Subtitle font size"},
      {"rule_key": "color", "rule_value": "#FFFFFF", "description": "Subtitle primary text color"},
      {"rule_key": "outline_color", "rule_value": "#000000", "description": "Subtitle outline/shadow color"},
      {"rule_key": "position", "rule_value": "bottom-center", "description": "Subtitle position on screen"},
      {"rule_key": "has_outline", "rule_value": "true", "description": "Whether subtitles have outline/shadow"}
    ],
    "audio": [
      {"rule_key": "has_voiceover", "rule_value": "false", "description": "Whether the video has spoken narration"},
      {"rule_key": "bgm_style", "rule_value": "upbeat electronic", "description": "Background music style"},
      {"rule_key": "bgm_volume", "rule_value": "0.8", "description": "BGM volume level (higher when no voiceover)"}
    ],
    "output": [
      {"rule_key": "resolution", "rule_value": "1080x1920", "description": "Output resolution"},
      {"rule_key": "has_opening", "rule_value": "true", "description": "Include opening/hook segment"},
      {"rule_key": "opening_duration", "rule_value": "2.0", "description": "Opening segment duration in seconds"},
      {"rule_key": "has_ending", "rule_value": "true", "description": "Include ending/logo segment"},
      {"rule_key": "ending_duration", "rule_value": "3.0", "description": "Ending segment duration in seconds"}
    ]
  }
}

IMPORTANT:
- Use the raw analysis data to fill in ACTUAL values, not defaults.
- For subtitle styling, use the OCR/heuristic results provided.
- If no voiceover is detected (empty ASR), set has_voiceover=false and bgm_volume higher (0.7-0.9).
- Category detection: if the content appears to be a company promo/宣传, use "公司宣传".
- Keep values simple: strings, simple numbers, no nested objects."""


async def extract_sop_from_video(video_path: str, gateway=None) -> dict:
    """Analyze a finished reference video and extract a production recipe.

    Pipeline: ffprobe metadata → scene detection → subtitle OCR analysis → LLM synthesis.
    All steps run locally except the final LLM synthesis.
    """
    import os as _os
    from app.utils.video import get_video_metadata, detect_scenes, analyze_subtitle_style

    if gateway is None:
        gateway = AIGateway()

    # ── Step 1: Technical metadata ──
    logger.info(f"[VideoSOP] Extracting metadata from: {video_path}")
    meta = get_video_metadata(video_path)
    total_duration = meta.get("duration", 0)
    resolution = meta.get("resolution", "1080x1920")
    fps = meta.get("fps", 30)

    # ── Step 2: Scene detection ──
    logger.info(f"[VideoSOP] Detecting scenes...")
    segments = detect_scenes(video_path, threshold=0.4)
    shot_durations = [end - start for start, end in segments]
    shot_count = len(segments)
    avg_shot = round(sum(shot_durations) / len(shot_durations), 2) if shot_durations else 0
    min_shot = round(min(shot_durations), 2) if shot_durations else 0
    max_shot = round(max(shot_durations), 2) if shot_durations else 0

    # ── Step 3: Subtitle style analysis ──
    logger.info(f"[VideoSOP] Analyzing subtitle style...")
    subtitle_info = analyze_subtitle_style(video_path)

    # ── Step 4: Determine pace ──
    if avg_shot <= 1.5:
        pace = "fast"
    elif avg_shot <= 3.0:
        pace = "medium"
    else:
        pace = "slow"

    # ── Step 5: Compile raw analysis for LLM ──
    raw_analysis = {
        "technical": {
            "resolution": resolution,
            "fps": fps,
            "total_duration": round(total_duration, 1),
        },
        "editing": {
            "shot_count": shot_count,
            "avg_shot_duration": avg_shot,
            "min_shot_duration": min_shot,
            "max_shot_duration": max_shot,
            "detected_pace": pace,
            "shot_durations_sample": [round(d, 2) for d in shot_durations[:10]],
        },
        "subtitle_analysis": subtitle_info,
        "audio_hint": "Pure BGM video — no voiceover detected" if not subtitle_info.get("sample_texts") else
                     f"Text overlay detected — likely no voiceover (text count: {len(subtitle_info.get('sample_texts', []))})",
    }

    logger.info(f"[VideoSOP] Raw analysis: {json.dumps(raw_analysis, ensure_ascii=False)[:500]}")

    # ── Step 6: LLM synthesis ──
    prompt = f"{VIDEO_ANALYSIS_PROMPT}\n\nRaw video analysis data:\n{json.dumps(raw_analysis, ensure_ascii=False, indent=2)}"

    try:
        result = await gateway.llm_chat(
            task=LLMTask.SOP_EXTRACT,
            messages=[
                {"role": "system", "content": "You are a video production recipe extraction specialist. Return ONLY valid JSON."},
                {"role": "user", "content": prompt},
            ],
            max_tokens=4096,
            temperature=0.3,
        )
        content = result.content
        if "```" in content:
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
        content = content.strip()
        recipe = json.loads(content)
    except Exception as e:
        logger.error(f"[VideoSOP] LLM synthesis failed: {e}")
        recipe = _fallback_video_recipe(raw_analysis, subtitle_info, total_duration, shot_count, avg_shot, resolution, pace)

    # Attach raw analysis context for debugging
    recipe["_raw_analysis"] = raw_analysis
    return recipe


def _fallback_video_recipe(raw_analysis: dict, subtitle_info: dict,
                           total_duration: float, shot_count: int,
                           avg_shot: float, resolution: str, pace: str) -> dict:
    """Generate a production recipe without LLM when synthesis fails."""
    return {
        "summary": f"{shot_count}-shot short video, {total_duration:.0f}s, {pace} pace",
        "category": "通用",
        "rules": {
            "clip": [
                {"rule_key": "total_duration", "rule_value": str(round(total_duration)), "description": "Target total duration"},
                {"rule_key": "shot_count", "rule_value": str(shot_count), "description": "Number of shots"},
                {"rule_key": "avg_shot_duration", "rule_value": str(avg_shot), "description": "Average shot duration"},
                {"rule_key": "min_shot_duration", "rule_value": str(raw_analysis["editing"]["min_shot_duration"]), "description": "Minimum shot duration"},
                {"rule_key": "max_shot_duration", "rule_value": str(raw_analysis["editing"]["max_shot_duration"]), "description": "Maximum shot duration"},
                {"rule_key": "pace", "rule_value": pace, "description": "Editing rhythm"},
                {"rule_key": "transition_style", "rule_value": "cut", "description": "Transition type"},
            ],
            "subtitle": [
                {"rule_key": "font", "rule_value": "PingFang SC Bold", "description": "Subtitle font"},
                {"rule_key": "font_size", "rule_value": str(subtitle_info.get("font_size_estimate", 48)), "description": "Subtitle size"},
                {"rule_key": "color", "rule_value": subtitle_info.get("primary_color", "#FFFFFF"), "description": "Subtitle color"},
                {"rule_key": "outline_color", "rule_value": subtitle_info.get("outline_color", "#000000"), "description": "Outline color"},
                {"rule_key": "position", "rule_value": subtitle_info.get("position", "bottom-center"), "description": "Subtitle position"},
                {"rule_key": "has_outline", "rule_value": str(subtitle_info.get("outline_detected", False)).lower(), "description": "Has outline"},
            ],
            "audio": [
                {"rule_key": "has_voiceover", "rule_value": "false", "description": "Has voiceover"},
                {"rule_key": "bgm_style", "rule_value": "upbeat", "description": "BGM style"},
                {"rule_key": "bgm_volume", "rule_value": "0.8", "description": "BGM volume (no voiceover → higher)"},
            ],
            "output": [
                {"rule_key": "resolution", "rule_value": resolution, "description": "Output resolution"},
                {"rule_key": "has_opening", "rule_value": "true", "description": "Include opening"},
                {"rule_key": "has_ending", "rule_value": "true", "description": "Include ending"},
            ],
        },
    }


def _default_sop_rules() -> dict:
    return {
        "summary": "Default short-video production rules (AI extraction unavailable)",
        "rules": {
            "clip": [
                {"rule_key": "max_scene_duration", "rule_value": "5", "description": "Max seconds per shot"},
                {"rule_key": "transition_style", "rule_value": "cut", "description": "Transition type"},
                {"rule_key": "pace", "rule_value": "medium", "description": "Editing rhythm"},
            ],
            "subtitle": [
                {"rule_key": "font", "rule_value": "PingFang SC Bold", "description": "Subtitle font"},
                {"rule_key": "font_size", "rule_value": "48", "description": "Subtitle size"},
                {"rule_key": "color", "rule_value": "#FFFFFF", "description": "Subtitle color"},
                {"rule_key": "position", "rule_value": "bottom-center", "description": "Subtitle position"},
            ],
            "audio": [
                {"rule_key": "bgm_style", "rule_value": "upbeat", "description": "BGM style"},
                {"rule_key": "bgm_volume", "rule_value": "0.3", "description": "BGM volume"},
            ],
            "output": [
                {"rule_key": "resolution", "rule_value": "1080x1920", "description": "Output resolution"},
                {"rule_key": "has_opening", "rule_value": "true", "description": "Include opening"},
                {"rule_key": "has_ending", "rule_value": "true", "description": "Include ending"},
            ],
        },
    }
