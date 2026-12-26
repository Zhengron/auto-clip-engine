"""Step: 字幕渲染 — MoviePy TextClip 逐条叠加，样式来自 OCR 提取。"""
import os
import shutil
from app.agents.pipeline import PipelineContext, PipelineStatus


class SubtitleStep:
    """用 MoviePy TextClip 渲染字幕，样式优先 OCR 提取，其次 SOP 配置。"""

    async def execute(self, ctx: PipelineContext) -> PipelineContext:
        ctx.status = PipelineStatus.SUBTITLING

        output_dir = os.environ.get("OUTPUT_DIR", "data/outputs")
        os.makedirs(output_dir, exist_ok=True)
        final_path = os.path.join(output_dir, f"{ctx.task_id}_final.mp4")

        if not ctx.video_path or not os.path.exists(ctx.video_path):
            ctx.final_video = final_path
            return ctx

        timeline = ctx.timeline or []
        if not timeline:
            shutil.copy(ctx.video_path, final_path)
            ctx.final_video = final_path
            return ctx

        # 保存 SRT 文件（兼容/存档用）
        _build_srt_file(ctx)

        try:
            self._render_with_moviepy(ctx, timeline, final_path)
        except Exception:
            # MoviePy 渲染失败 → 回退：直接复制无字幕版
            shutil.copy(ctx.video_path, final_path)

        ctx.final_video = final_path
        return ctx

    def _render_with_moviepy(self, ctx: PipelineContext, timeline: list,
                              output_path: str) -> None:
        from moviepy import VideoFileClip, TextClip, CompositeVideoClip

        style = _resolve_style(ctx)
        video = VideoFileClip(ctx.video_path)
        text_clips = []

        elapsed = 0.0
        for i, evt in enumerate(timeline):
            dur = evt.get("duration", 3.0)
            start_t = elapsed
            end_t = elapsed + dur
            elapsed = end_t

            text = evt.get("subtitle_text") or evt.get("description", "")
            if not text.strip():
                continue

            # 创建字幕条
            try:
                tc = TextClip(
                    text=text,
                    font=style.get("font", "PingFang SC"),
                    font_size=int(style.get("font_size", 48)),
                    color=style.get("color", "#FFFFFF"),
                    stroke_color=style.get("outline_color", "#000000"),
                    stroke_width=style.get("outline_width", 2),
                    duration=dur,
                )
            except Exception:
                # 某些字体参数可能不兼容，回退到基础参数
                tc = TextClip(
                    text=text,
                    font_size=int(style.get("font_size", 48)),
                    color=style.get("color", "#FFFFFF"),
                    duration=dur,
                )

            # 位置：根据 OCR 结果
            position = style.get("position", "bottom-center")
            pos_map = {
                "bottom-center": ("center", video.h - tc.h - 60),
                "top-center": ("center", 60),
                "center": ("center", "center"),
            }
            tc = tc.with_position(pos_map.get(position, ("center", video.h - tc.h - 60)))
            tc = tc.with_start(start_t)
            text_clips.append(tc)

        if text_clips:
            final = CompositeVideoClip([video, *text_clips])
            final.write_videofile(
                output_path, codec="libx264", audio_codec="aac",
                fps=30, preset="medium", logger=None,
            )
            final.close()
        else:
            video.write_videofile(
                output_path, codec="libx264", audio_codec="aac",
                fps=30, preset="medium", logger=None,
            )

        video.close()
        for tc in text_clips:
            tc.close()


def _resolve_style(ctx: PipelineContext) -> dict:
    """优先 OCR 提取样式，其次 SOP 配置，最后默认值。"""
    ocr = ctx.subtitle_style or {}

    # 从 OCR 结果提取
    style = {
        "position": ocr.get("position", "bottom-center"),
        "font_size": ocr.get("font_size_estimate", 48),
        "color": ocr.get("primary_color", "#FFFFFF"),
        "outline_color": ocr.get("outline_color", "#000000"),
        "outline_detected": ocr.get("outline_detected", False),
        "outline_width": 3 if ocr.get("outline_detected") else 2,
    }

    # SOP 配置覆盖（如果 OCR 未检测到）
    if not ocr.get("detected"):
        for item in ctx.sop_config.get("subtitle", []):
            key = item.get("rule_key")
            val = item.get("rule_value")
            if key == "font":
                style["font"] = val
            elif key == "font_size":
                style["font_size"] = int(val)
            elif key == "color":
                style["color"] = val

    # 字体：OCR 不确定时用通用中文字体
    style.setdefault("font", "PingFang SC")

    return style


def _build_srt_file(ctx: PipelineContext) -> str:
    """从时间线生成 SRT 文件（存档/兼容用）。"""
    timeline = ctx.timeline or []
    if not timeline:
        return ""

    elapsed = 0.0
    lines = []
    for i, evt in enumerate(timeline, 1):
        start = elapsed
        dur = evt.get("duration", 4.0)
        end = elapsed + dur
        elapsed = end
        text = evt.get("subtitle_text") or evt.get("description", "")

        lines.append(str(i))
        lines.append(f"{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}")
        lines.append(text)
        lines.append("")

    srt_path = ctx.subtitle_srt or os.path.join(
        os.environ.get("OUTPUT_DIR", "data/outputs"), f"{ctx.task_id}.srt"
    )
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    return srt_path


def _fmt_srt_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
