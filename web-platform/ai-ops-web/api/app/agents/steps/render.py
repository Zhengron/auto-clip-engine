"""Step: 合成渲染 — MoviePy 多风格转场 + BGM 混音 → 输出 MP4。"""
import os
import random
import tempfile
from app.agents.pipeline import PipelineContext, PipelineStatus
from app.utils.video import ffmpeg_available

# 转场风格池
TRANSITIONS = [
    {"name": "hard_cut",    "fade_in": 0.0,  "fade_out": 0.0},   # 硬切，快节奏
    {"name": "quick_fade",  "fade_in": 0.1,  "fade_out": 0.1},   # 快速闪黑
    {"name": "soft_fade",   "fade_in": 0.25, "fade_out": 0.25},  # 柔和过渡
    {"name": "asym_in",     "fade_in": 0.3,  "fade_out": 0.05},  # 缓入快出
    {"name": "asym_out",    "fade_in": 0.05, "fade_out": 0.3},   # 快入缓出
    {"name": "hard_cut",    "fade_in": 0.0,  "fade_out": 0.0},   # 硬切（多出现）
    {"name": "soft_fade",   "fade_in": 0.2,  "fade_out": 0.2},
    {"name": "quick_fade",  "fade_in": 0.12, "fade_out": 0.12},
]


class RenderStep:
    """MoviePy 渲染：多风格转场交替 + BGM → 输出。"""

    async def execute(self, ctx: PipelineContext) -> PipelineContext:
        ctx.status = PipelineStatus.RENDERING

        if not ffmpeg_available():
            raise RuntimeError("FFmpeg 未安装，无法渲染。")

        timeline = ctx.timeline or []
        if not timeline:
            raise RuntimeError("没有时间线数据，无法渲染。")

        output_dir = os.environ.get("OUTPUT_DIR", "data/outputs")
        os.makedirs(output_dir, exist_ok=True)

        try:
            from moviepy import (
                VideoFileClip, AudioFileClip, concatenate_videoclips,
                CompositeAudioClip, vfx,
            )

            clips = []
            for i, evt in enumerate(timeline):
                src = evt["source_file"]
                start = evt["start"]
                end = evt["end"]

                if not os.path.exists(src):
                    continue

                try:
                    clip = VideoFileClip(src).subclipped(start, end)

                    # 选转场风格：打乱顺序后轮换
                    t = TRANSITIONS[i % len(TRANSITIONS)]

                    effects = []
                    # 第一条 clip 始终带淡入（开场从黑屏进入）
                    if i == 0 and t["fade_in"] < 0.15:
                        effects.append(vfx.FadeIn(0.25))
                    elif t["fade_in"] > 0:
                        effects.append(vfx.FadeIn(t["fade_in"]))

                    # 最后一条 clip 始终带淡出（结尾渐黑）
                    if i == len(timeline) - 1:
                        effects.append(vfx.FadeOut(0.3))
                    elif t["fade_out"] > 0:
                        effects.append(vfx.FadeOut(t["fade_out"]))

                    if effects:
                        clip = clip.with_effects(effects)

                    clips.append(clip)
                except Exception:
                    continue

            if not clips:
                raise RuntimeError("没有成功加载任何素材片段。")

            # 拼接
            final = concatenate_videoclips(clips, method="compose")

            # BGM 混音
            bgm_path = ctx.sop_config.get("bgm_path")
            if bgm_path and os.path.exists(bgm_path):
                try:
                    bgm = AudioFileClip(bgm_path)
                    if bgm.duration < final.duration:
                        from moviepy import afx
                        bgm = bgm.with_effects([afx.AudioLoop(duration=final.duration)])
                    else:
                        bgm = bgm.subclipped(0, final.duration)
                    bgm = bgm.with_effects([afx.MultiplyVolume(0.3)])
                    if final.audio:
                        final = final.with_audio(CompositeAudioClip([final.audio, bgm]))
                    else:
                        final = final.with_audio(bgm)
                except Exception:
                    pass

            # 输出
            video_path = os.path.join(output_dir, f"{ctx.task_id}.mp4")
            final.write_videofile(
                video_path, codec="libx264", audio_codec="aac",
                fps=30, preset="medium", logger=None,
            )

            for c in clips:
                c.close()
            final.close()

            ctx.video_path = video_path
            ctx.subtitle_srt = os.path.join(tempfile.gettempdir(),
                                            f"{ctx.task_id}_subtitle.srt")

        except Exception:
            raise

        return ctx
