from app.gateway.router import AIGateway
from app.agents.pipeline import ClipPipeline, PipelineContext


class ClipAgent:
    """High-level agent that orchestrates the full clip pipeline."""

    def __init__(self, gateway: AIGateway | None = None):
        self.gateway = gateway or AIGateway()

    async def create_clip(self, material_paths: list, script_text: str, template_id: str, **kwargs) -> dict:
        """Create a single clip from materials + script + template."""
        import uuid
        task_id = str(uuid.uuid4())

        ctx = PipelineContext(
            task_id=task_id,
            material_paths=material_paths,
            script_text=script_text,
            template_id=template_id,
            sop_config=kwargs.get("sop_config", {}),
        )

        pipeline = ClipPipeline(self.gateway)
        ctx = await pipeline.run(ctx)

        return {
            "task_id": task_id,
            "status": ctx.status.value if hasattr(ctx.status, "value") else ctx.status,
            "final_video": ctx.final_video,
            "subtitle_srt": ctx.subtitle_srt,
        }
