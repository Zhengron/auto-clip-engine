import uuid
import json
import asyncio
import logging
from datetime import datetime
from sqlalchemy.orm import Session
from app.models.task import Task
from app.schemas.task import CreateTaskRequest
from app.database import SessionLocal
from app.config import settings

logger = logging.getLogger(__name__)


async def create_task(req: CreateTaskRequest, user_id: int, db: Session) -> Task:
    task_id = str(uuid.uuid4())
    task = Task(
        id=task_id,
        user_id=user_id,
        status="pending",
        material_paths=json.dumps(req.material_paths),
        material_count=len(req.material_paths),
        script_text=req.script_text,
        template_id=req.template_id,
        sop_config_used=json.dumps(req.subtitle_style or {}),
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    # 触发后台流水线（不阻塞响应）
    asyncio.create_task(run_pipeline_bg(
        task_id=task_id,
        material_paths=req.material_paths,
        script_text=req.script_text,
        template_id=req.template_id,
        subtitle_style=req.subtitle_style or {},
        reference_video=req.reference_video or "",
    ))
    return task


async def run_pipeline_bg(task_id: str, material_paths: list, script_text: str,
                          template_id: str, subtitle_style: dict,
                          reference_video: str = ""):
    """后台执行剪辑流水线，逐步更新 DB 状态 + 推送 SSE 进度。"""
    from app.gateway.router import AIGateway
    from app.agents.pipeline import ClipPipeline, PipelineContext

    # Redis for SSE (gracefully degrade if unavailable)
    redis_client = None
    try:
        import redis as _redis
        redis_client = _redis.from_url(settings.redis_url)
    except Exception:
        pass

    db = SessionLocal()
    start_ts = datetime.utcnow()

    # Load active SOP rules to pass into pipeline
    sop_config = {"subtitle": subtitle_style}
    try:
        from app.models.sop import SOPRule
        rules = db.query(SOPRule).all()
        grouped: dict = {}
        for r in rules:
            grouped.setdefault(r.category, []).append({"rule_key": r.rule_key, "rule_value": r.rule_value})
        sop_config.update(grouped)
    except Exception:
        pass

    step_progress = {
        "PreprocessStep": 20, "TranscribeStep": 30, "ParseScriptStep": 45,
        "MatchStep": 60, "RenderStep": 85, "SubtitleStep": 100,
    }

    async def on_progress(step_name, status, _pct):
        pct = step_progress.get(step_name, 0)
        t = db.query(Task).filter(Task.id == task_id).first()
        if t:
            t.status = "processing"
            t.current_step = step_name
            t.progress = pct
            db.commit()
        if redis_client:
            try:
                redis_client.publish(f"task:{task_id}:progress", json.dumps({
                    "task_id": task_id, "status": "processing",
                    "current_step": step_name, "progress": pct,
                }))
            except Exception:
                pass

    try:
        gateway = AIGateway()
        pipeline = ClipPipeline(gateway)
        ctx = PipelineContext(
            task_id=task_id, material_paths=material_paths,
            script_text=script_text, template_id=template_id, sop_config=sop_config,
            reference_video=reference_video,
        )
        ctx = await pipeline.run(ctx, on_progress=on_progress)

        # Success
        t = db.query(Task).filter(Task.id == task_id).first()
        if t:
            t.status = "completed"
            t.progress = 100
            t.current_step = "completed"
            t.result_video = ctx.final_video
            t.result_subtitle = ctx.subtitle_srt
            t.processing_time = (datetime.utcnow() - start_ts).total_seconds()
            t.completed_at = datetime.utcnow()
            db.commit()
        if redis_client:
            try:
                redis_client.publish(f"task:{task_id}:progress", json.dumps({
                    "task_id": task_id, "status": "completed", "progress": 100,
                    "current_step": "completed",
                    "result": {"video_url": _to_url(ctx.final_video), "subtitle_url": _to_url(ctx.subtitle_srt), "cover_url": ""},
                }))
            except Exception:
                pass

    except Exception as e:
        logger.exception(f"Pipeline failed for task {task_id}")
        t = db.query(Task).filter(Task.id == task_id).first()
        if t:
            t.status = "failed"
            t.error_message = str(e)
            db.commit()
        if redis_client:
            try:
                redis_client.publish(f"task:{task_id}:progress", json.dumps({
                    "task_id": task_id, "status": "failed", "error": str(e),
                }))
            except Exception:
                pass
    finally:
        db.close()
        if redis_client:
            try:
                redis_client.close()
            except Exception:
                pass


def _to_url(path: str) -> str:
    """Map a local output path to a servable URL under /outputs/."""
    if not path:
        return ""
    import os
    return f"/outputs/{os.path.basename(path)}"


def get_task_status(task_id: str, db: Session) -> Task | None:
    return db.query(Task).filter(Task.id == task_id).first()


def list_user_tasks(user_id: int, page: int, page_size: int, db: Session):
    query = db.query(Task).filter(Task.user_id == user_id).order_by(Task.created_at.desc())
    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()
    return items, total


def delete_task_by_id(task_id: str, db: Session):
    task = db.query(Task).filter(Task.id == task_id).first()
    if task:
        db.delete(task)
        db.commit()
