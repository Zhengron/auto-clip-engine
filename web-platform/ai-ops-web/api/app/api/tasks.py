import json
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from typing import Optional
from app.database import get_db
from app.models.task import Task
from app.models.user import User
from app.schemas.task import CreateTaskRequest, TaskResponse, TaskListResponse, TaskResult
from app.api.deps import get_current_user
from app.services.task_service import create_task, get_task_status, list_user_tasks, delete_task_by_id

router = APIRouter()


@router.post("/", response_model=TaskResponse)
async def create_clip_task(
    req: CreateTaskRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = await create_task(req, current_user.id, db)
    return TaskResponse(
        task_id=task.id,
        status=task.status,
        progress=task.progress,
        current_step=task.current_step,
    )


@router.get("/", response_model=TaskListResponse)
async def list_tasks(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    items, total = list_user_tasks(current_user.id, page, page_size, db)
    return TaskListResponse(
        items=[
            TaskResponse(
                task_id=t.id,
                status=t.status,
                progress=t.progress,
                current_step=t.current_step,
                result=TaskResult(video_url=t.result_video, subtitle_url=t.result_subtitle, cover_url=t.result_cover) if t.status == "completed" else None,
                error=t.error_message,
                created_at=t.created_at,
            )
            for t in items
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{task_id}", response_model=TaskResponse)
async def get_task(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = get_task_status(task_id, db)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return TaskResponse(
        task_id=task.id,
        status=task.status,
        progress=task.progress,
        current_step=task.current_step,
        result=TaskResult(video_url=task.result_video, subtitle_url=task.result_subtitle, cover_url=task.result_cover) if task.status == "completed" else None,
        error=task.error_message,
        created_at=task.created_at,
    )


@router.delete("/{task_id}")
async def delete_task(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    delete_task_by_id(task_id, db)
    return {"message": "Deleted"}


@router.get("/{task_id}/stream")
async def stream_task_progress(task_id: str):
    """SSE endpoint for real-time task progress"""
    import redis.asyncio as aioredis
    from app.config import settings

    async def event_generator():
        try:
            r = aioredis.from_url(settings.redis_url)
            pubsub = r.pubsub()
            await pubsub.subscribe(f"task:{task_id}:progress")
        except Exception:
            yield f"data: {json.dumps({'task_id': task_id, 'status': 'disconnected', 'error': 'Redis 不可用，进度推送已降级'})}\n\n"
            return

        try:
            async for message in pubsub.listen():
                if message["type"] == "message":
                    data = json.loads(message["data"])
                    yield f"data: {json.dumps(data)}\n\n"
                    if data.get("status") in ("completed", "failed"):
                        break
        finally:
            await pubsub.unsubscribe(f"task:{task_id}:progress")
            await r.close()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )
