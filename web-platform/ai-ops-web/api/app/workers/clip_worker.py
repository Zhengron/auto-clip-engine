import json
import redis
from app.config import settings
from app.workers.celery_app import celery_app
from app.gateway.router import AIGateway
from app.agents.pipeline import ClipPipeline, PipelineContext


@celery_app.task(bind=True)
def run_clip_pipeline(self, task_id: str, **kwargs):
    """Async Celery task: execute full clip pipeline"""
    r = redis.from_url(settings.redis_url)

    def publish_progress(step_name, status, progress_pct):
        r.publish(
            f"task:{task_id}:progress",
            json.dumps({
                "task_id": task_id,
                "status": status.value if hasattr(status, "value") else status,
                "current_step": step_name,
                "progress": progress_pct,
            }),
        )

    try:
        gateway = AIGateway()
        pipeline = ClipPipeline(gateway)

        ctx = PipelineContext(
            task_id=task_id,
            material_paths=kwargs.get("material_paths", []),
            script_text=kwargs.get("script_text", ""),
            template_id=kwargs.get("template_id", "default"),
            sop_config=kwargs.get("sop_config", {}),
        )

        # Run pipeline synchronously in Celery worker
        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        ctx = loop.run_until_complete(pipeline.run(ctx, on_progress=publish_progress))
        loop.close()

        publish_progress("completed", "completed", 100)
        return {"task_id": task_id, "status": "completed", "final_video": ctx.final_video}

    except Exception as e:
        publish_progress("failed", "failed", 0)
        r.publish(
            f"task:{task_id}:progress",
            json.dumps({"task_id": task_id, "status": "failed", "error": str(e)}),
        )
        raise
    finally:
        r.close()
