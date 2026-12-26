from app.agents.pipeline import PipelineContext, PipelineStatus


class TranscribeStep:
    def __init__(self, gateway):
        self.gateway = gateway

    async def execute(self, ctx: PipelineContext) -> PipelineContext:
        ctx.status = PipelineStatus.TRANSCRIBING
        for seg in ctx.segments:
            seg["transcript"] = "[Transcription pending]"
            seg["words"] = []
        return ctx
