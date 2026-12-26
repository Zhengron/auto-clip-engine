"""Step: 素材预处理 — 遍历所有素材做场景切分，样片不参与剪辑。"""
import os
import logging
from app.agents.pipeline import PipelineContext, PipelineStatus
from app.utils.video import get_video_metadata, detect_scenes, ffmpeg_available

logger = logging.getLogger(__name__)


class PreprocessStep:
    """遍历所有素材路径，生成可剪辑片段。参考样片不参与剪辑。"""

    async def execute(self, ctx: PipelineContext) -> PipelineContext:
        ctx.status = PipelineStatus.PREPROCESSING

        if not ffmpeg_available():
            raise RuntimeError("FFmpeg 未安装，无法处理视频。请先安装 ffmpeg/ffprobe。")

        ref = ctx.reference_video
        ref_abs = os.path.abspath(ref) if ref else ""

        # 区分样片和素材
        clip_sources = []
        for p in ctx.material_paths:
            p_abs = os.path.abspath(p)
            if ref_abs and p_abs == ref_abs:
                logger.info(f"[Preprocess] 跳过样片（仅提取样式）: {p}")
                continue
            clip_sources.append(p)

        if not clip_sources:
            # 回退：没有独立素材时，用所有文件（包括样片）作为素材
            logger.warning("[Preprocess] 排除样片后无可剪辑素材，回退使用全部文件")
            clip_sources = list(ctx.material_paths)

        logger.info(f"[Preprocess] 样片: {ref or '无'}")
        logger.info(f"[Preprocess] 可剪辑素材 ({len(clip_sources)} 个): {[os.path.basename(p) for p in clip_sources]}")

        segments = []
        for idx, video_path in enumerate(clip_sources):
            meta = get_video_metadata(video_path)
            if not meta.get("exists") or meta.get("duration", 0) <= 0:
                logger.warning(f"[Preprocess] 跳过无效文件: {video_path}")
                continue

            # 场景切分：长素材切成多段，短素材整段用
            if meta["duration"] > 8:
                scenes = detect_scenes(video_path)
            else:
                scenes = [(0.0, meta["duration"])]

            logger.info(f"[Preprocess] {os.path.basename(video_path)}: {meta['duration']:.1f}s, "
                        f"{meta['resolution']}, {len(scenes)} 个片段")

            for s_idx, (start, end) in enumerate(scenes):
                segments.append({
                    "id": f"{ctx.task_id}_m{idx}_s{s_idx}",
                    "source_file": video_path,
                    "category": os.path.basename(os.path.dirname(video_path)),
                    "start_time": round(start, 2),
                    "end_time": round(end, 2),
                    "duration": round(end - start, 2),
                    "resolution": meta.get("resolution"),
                    "quality_score": 0.8,
                })

        if not segments:
            raise RuntimeError(f"没有可用的视频素材片段（共 {len(clip_sources)} 个文件）。请检查上传的文件是否有效。")

        logger.info(f"[Preprocess] 共生成 {len(segments)} 个可剪辑片段")
        ctx.segments = segments
        return ctx
