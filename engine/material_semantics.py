"""素材语义层：出镜说话检测 + 语义分类 + 口播优质优先（P1-1b）。

本地优先、GPU 可选：
- speech_segments: FFmpeg silencedetect 派生说话占比/段落（纯本地）。
- transcribe_openai: OpenAI 兼容 /v1/audio/transcriptions（可选，Whisper 9886）。
- classify_message_by_rules: 转写文本 → 信息角色（第一转化句/优势/证明/CTA/无关），
  规则引擎对照客户档案文案分类；LLM 增强在后续接入（9888）。
- apply_semantics: 合并 ScreenResult —— 出镜 + 说话 + 语义匹配 → 优先级提升，
  并可把「质量中等但语义高价值」的素材从 needs_review 提升为 approved（口播优质优先）。
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping, Sequence

from material_intake import DECISION_APPROVE, DECISION_REVIEW, ScreenResult

MESSAGE_ROLES = ("first_sentence", "hook", "advantage", "proof", "cta", "irrelevant")

try:
    import requests as _requests  # type: ignore
except ImportError:  # pragma: no cover - 无网络依赖时 ASR 转写自动降级
    _requests = None

# 默认语义词库（对照客户档案 copy 分类；新客户档案可覆盖）
DEFAULT_MESSAGE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "first_sentence": ("试用", "工厂", "老板", "推广", "短视频", "拍"),
    "hook": ("怕", "担心", "没效果", "效果差", "不了解", "不适合", "成本", "预算"),
    "advantage": ("团队", "服务", "全包", "专业", "经验", "负责", "一站式", "案例"),
    "proof": ("超过", "千家", "行业", "年", "覆盖", "项目经理", "客户", "成立"),
    "cta": ("了解", "咨询", "见面", "看案例", "方案", "联系", "后台", "约"),
}


def _run(cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def speech_segments(path: str | Path, *, silence_db: float = -35.0, min_gap: float = 0.8) -> dict[str, Any]:
    """基于 silencedetect 的说话占比/段落（纯本地 VAD 代理）。"""
    from material_intake import probe_media

    probe = probe_media(path)
    if probe.has_audio is False:
        duration = probe.duration_seconds or 0.0
        return {
            "duration_seconds": round(duration, 3),
            "speaking_ratio": 0.0,
            "silent_segments": [],
            "silent_count": 0,
        }
    result = _run(
        ["ffmpeg", "-v", "info", "-i", str(path), "-af",
         f"silencedetect=noise={silence_db}dB:d={min_gap}", "-f", "null", "-"]
    )
    duration = None
    import re as _re

    for line in result.stderr.splitlines():
        m = _re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", line)
        if m:
            duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
            break
    silent_segments: list[list[float]] = []
    start: float | None = None
    for line in result.stderr.splitlines():
        text = line.strip()
        if "silence_start:" in text:
            try:
                start = float(text.split(":", 1)[1].strip())
            except ValueError:
                start = None
        elif "silence_end:" in text and start is not None:
            try:
                end = float(text.split(":", 1)[1].strip())
                silent_segments.append([round(start, 2), round(end, 2)])
            except ValueError:
                pass
            start = None
    if duration is None:
        duration = probe.duration_seconds or 0.0
    silent_duration = sum(end - start for start, end in silent_segments) if duration > 0 else 0.0
    speaking_ratio = 0.0 if duration <= 0 else min(1.0, max(0.0, (duration - silent_duration) / duration))
    return {
        "duration_seconds": round(duration, 3),
        "speaking_ratio": round(speaking_ratio, 3),
        "silent_segments": silent_segments[:8],
        "silent_count": len(silent_segments),
    }


def transcribe_openai(
    path: str | Path,
    *,
    endpoint: str | None = None,
    model: str = "whisper-1",
    api_key: str | None = None,
    language: str = "zh",
    timeout: float = 120.0,
) -> str | None:
    """OpenAI 兼容 /v1/audio/transcriptions；未配置 endpoint 或调用失败返回 None。"""
    if not endpoint:
        return None
    if _requests is None:
        return None
    try:
        with open(path, "rb") as handle:
            response = _requests.post(
                endpoint.rstrip("/") + "/audio/transcriptions",
                headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
                files={"file": (Path(path).name, handle, "video/mp4")},
                data={"model": model, "language": language, "response_format": "json"},
                timeout=timeout,
            )
        response.raise_for_status()
        payload = response.json()
        return str(payload.get("text", "")).strip() or None
    except Exception:
        return None


def classify_message_by_rules(
    text: str | None,
    *,
    keywords: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, Any]:
    """规则语义分类：转写文本 → 信息角色 + 命中关键词 + 置信度。"""
    if not text:
        return {"roles": ["irrelevant"], "matched": {}, "confidence": 0.0, "irrelevant": True}
    table = {key: tuple(values) for key, values in (keywords or DEFAULT_MESSAGE_KEYWORDS).items()}
    scores: dict[str, int] = {}
    matched: dict[str, list[str]] = {}
    for role, words in table.items():
        hits = [word for word in words if word in text]
        if hits:
            scores[role] = len(hits)
            matched[role] = hits
    if not scores:
        return {"roles": ["irrelevant"], "matched": {}, "confidence": 0.0, "irrelevant": True}
    total = sum(scores.values())
    top = max(scores, key=scores.get)
    confidence = round(scores[top] / total, 2)
    return {
        "roles": sorted(scores, key=scores.get, reverse=True),
        "matched": {role: matched[role] for role in scores},
        "confidence": confidence,
        "irrelevant": False,
        "top_role": top,
    }


def apply_semantics(
    result: ScreenResult,
    *,
    transcript: str | None = None,
    speech: Mapping[str, Any] | None = None,
    classification: Mapping[str, Any] | None = None,
    profile: Mapping[str, Any] | None = None,
) -> ScreenResult:
    """把语义信息合并进 ScreenResult：semantic_tags + 优先级 + 决策提升。

    - 出镜 + 说话 + 语义命中（非无关）→ 「口播优质」优先剪辑。
    - 质量中等(≥0.62) 但「客户出镜 + 正在说话 + 语义高价值」→ needs_review 提升为 approved。
    """
    tags: list[str] = list(result.semantic_tags)
    boost = 0.0
    promote = False
    # 「口播优质」需满足：出镜 + 说话 + 语义非无关（规则判无关=素材无有效内容）
    on_message = classification is None or not classification.get("irrelevant")

    if speech:
        speaking = float(speech.get("speaking_ratio", 0.0))
        if speaking > 0.25:
            tags.append("speaking")
            boost += 8.0
        if speaking > 0.6:
            tags.append("heavy_speaking")
            boost += 4.0
    if classification and not classification.get("irrelevant"):
        tags.append(f"message:{classification.get('top_role', 'unknown')}")
        boost += 6.0
        if transcript:
            tags.append("has_transcript")
    if transcript:
        tags.append("transcribed")
    if result.talking_head and "speaking" in tags and on_message:
        tags.append("talking_head_priority")
        boost += 7.0
    if (
        result.decision == DECISION_REVIEW
        and result.talking_head
        and "speaking" in tags
        and on_message
        and result.quality_score >= 0.62
    ):
        promote = True
        tags.append("promoted_by_talking_head")

    updated = replace(
        result,
        semantic_tags=sorted(set(tags)),
        priority_score=round(min(100.0, result.priority_score + boost), 1),
        decision=DECISION_APPROVE if promote else result.decision,
    )
    if promote and "promoted_by_talking_head" not in updated.reasons:
        updated.reasons.append("客户出镜+说话，语义高价值，提升入库")
    return updated


def enrich_pipeline(
    result: ScreenResult,
    path: str | Path,
    *,
    sidecar: Path | None = None,
    asr_endpoint: str | None = None,
    asr_model: str = "whisper-1",
    asr_api_key: str | None = None,
    profile: Mapping[str, Any] | None = None,
) -> ScreenResult:
    """端到端语义增强：说话检测（必做，本地）→ ASR 转写（可选）→ 规则分类 → 合并。"""
    from material_intake import talking_head_evidence

    if not result.talking_head and sidecar is not None:
        result = replace(result, talking_head=talking_head_evidence(path, sidecar))
    speech = speech_segments(path)
    transcript = transcribe_openai(path, endpoint=asr_endpoint, model=asr_model, api_key=asr_api_key)
    classification = classify_message_by_rules(transcript) if transcript else None
    return apply_semantics(
        result,
        transcript=transcript,
        speech=speech,
        classification=classification,
        profile=profile,
    )
