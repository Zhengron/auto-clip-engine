from dataclasses import dataclass, field
from typing import List, Optional
from enum import Enum


class PipelineStatus(str, Enum):
    PENDING = "pending"
    PREPROCESSING = "preprocessing"
    TRANSCRIBING = "transcribing"
    PARSING = "parsing_script"
    MATCHING = "matching"
    RENDERING = "rendering"
    SUBTITLING = "subtitling"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class PipelineContext:
    task_id: str
    material_paths: List[str]
    script_text: str
    template_id: str
    sop_config: dict = field(default_factory=dict)
    reference_video: str = ""   # 样片路径 — 仅用于提取字幕样式，不参与剪辑

    # Intermediate results
    segments: List = None
    transcript: dict = None
    scenes: List = None
    timeline: List = None
    video_path: str = None
    final_video: str = None
    subtitle_srt: str = None
    subtitle_style: dict = None  # OCR 提取的字幕样式（字体/颜色/字号/位置）

    status: PipelineStatus = PipelineStatus.PENDING
    error: str = None


class ClipPipeline:
    def __init__(self, gateway):
        self.gateway = gateway
        from app.config import settings
        from app.agents.steps.style_extract import StyleExtractStep
        from app.agents.steps.preprocess import PreprocessStep
        from app.agents.steps.arrange import ArrangeStep
        from app.agents.steps.render import RenderStep
        from app.agents.steps.face_blur import FaceBlurStep
        from app.agents.steps.subtitle import SubtitleStep

        # 第一步：从样片中 OCR 提取字幕样式
        self.steps = [StyleExtractStep()]

        # 第二步：素材预处理（遍历所有素材目录，带分类标签）
        self.steps.append(PreprocessStep())

        # 语音转文字为预留能力
        if settings.enable_transcribe:
            from app.agents.steps.transcribe import TranscribeStep
            self.steps.append(TranscribeStep(gateway))

        # 第三步：AI 编排 — 文案选句+排序+素材匹配，一步输出时间线
        # 第四步：MoviePy 渲染（淡入淡出转场 + BGM）
        # 第五步：MoviePy 字幕叠加（OCR 提取的样式）
        self.steps += [
            ArrangeStep(gateway),
            RenderStep(),
            FaceBlurStep(),
            SubtitleStep(),
        ]

    async def run(self, ctx: PipelineContext, on_progress=None) -> PipelineContext:
        for step in self.steps:
            step_name = step.__class__.__name__
            if on_progress:
                await on_progress(step_name, ctx.status, 0)
            try:
                ctx = await step.execute(ctx)
            except Exception as e:
                ctx.status = PipelineStatus.FAILED
                ctx.error = str(e)
                raise
        ctx.status = PipelineStatus.COMPLETED
        return ctx
