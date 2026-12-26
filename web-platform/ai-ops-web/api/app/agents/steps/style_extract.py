"""Step: 从参考样片中提取编辑模板 — 字幕样式 + 镜头节奏 + 时长结构。"""
import logging
from app.agents.pipeline import PipelineContext, PipelineStatus
from app.utils.video import (
    analyze_subtitle_style, get_video_metadata, detect_scenes, ffmpeg_available,
)

logger = logging.getLogger(__name__)


class StyleExtractStep:
    """从样片中提取完整编辑模板：字幕样式 + 镜头结构 + 节奏。"""

    async def execute(self, ctx: PipelineContext) -> PipelineContext:
        ref = ctx.reference_video

        # 默认模板
        ctx.subtitle_style = _default_style()
        ctx.sop_config["edit_template"] = _default_template()

        if not ref:
            logger.info("[Template] 无样片，使用默认模板")
            return ctx

        if not ffmpeg_available():
            logger.warning("[Template] FFmpeg 不可用，使用默认模板")
            return ctx

        # 1. OCR 字幕样式
        try:
            style = analyze_subtitle_style(ref)
            ctx.subtitle_style = style
            logger.info(f"[Template] 字幕样式: detected={style.get('detected')}, "
                        f"position={style.get('position')}, "
                        f"font_size={style.get('font_size_estimate')}, "
                        f"color={style.get('primary_color')}")
        except Exception as e:
            logger.warning(f"[Template] OCR 失败: {e}")

        # 2. 镜头结构分析
        try:
            meta = get_video_metadata(ref)
            duration = meta.get("duration", 0)
            if duration > 0:
                scenes = detect_scenes(ref)
                if not scenes:
                    scenes = [(0.0, duration)]

                # 抖音字幕视频：如果场景检测只找到1个镜头，按时长估算文案条数
                if len(scenes) <= 1 and duration > 0:
                    # 典型抖音字幕视频：每条文案 2-3 秒
                    est_lines = max(3, int(duration / 2.5))
                    avg_shot = round(duration / est_lines, 1)
                    logger.info(f"[Template] 场景检测仅1段({duration:.1f}s)，"
                                f"按时长估算为 {est_lines} 条文案 (~{avg_shot}s/条)")
                    # 生成均匀分布的"模拟镜头"
                    scenes = []
                    for i in range(est_lines):
                        start = round(i * avg_shot, 2)
                        end = round(min(start + avg_shot, duration), 2)
                        if end - start > 0.5:
                            scenes.append((start, end))

                shot_durations = [round(e - s, 2) for s, e in scenes]
                shot_durations.sort()
                n = len(shot_durations)
                avg_dur = round(sum(shot_durations) / n, 2) if n else duration
                min_dur = shot_durations[0] if n else duration
                max_dur = shot_durations[-1] if n else duration
                median_dur = shot_durations[n // 2] if n else duration
                shots_per_minute = round(n / (duration / 60), 1) if duration > 0 else 0

                template = {
                    "sample_duration": round(duration, 1),
                    "shot_count": n,
                    "avg_shot_duration": avg_dur,
                    "min_shot_duration": min_dur,
                    "max_shot_duration": max_dur,
                    "median_shot_duration": median_dur,
                    "shots_per_minute": shots_per_minute,
                    "resolution": meta.get("resolution", "1080x1920"),
                    "fps": meta.get("fps", 30),
                }
                ctx.sop_config["edit_template"] = template

                logger.info(f"[Template] 镜头结构: {n}个镜头, "
                            f"平均{avg_dur}s/镜, {shots_per_minute}镜/分钟, "
                            f"总{duration:.1f}s")
        except Exception as e:
            logger.warning(f"[Template] 结构分析失败: {e}")

        return ctx


def _default_style() -> dict:
    return {
        "detected": False,
        "position": "bottom-center",
        "font_size_estimate": 48,
        "primary_color": "#FFFFFF",
        "outline_color": "#000000",
        "outline_detected": False,
    }


def _default_template() -> dict:
    return {
        "sample_duration": 15.0,
        "shot_count": 5,
        "avg_shot_duration": 3.0,
        "min_shot_duration": 2.0,
        "max_shot_duration": 4.0,
        "median_shot_duration": 3.0,
        "shots_per_minute": 20.0,
        "resolution": "1080x1920",
        "fps": 30,
    }
