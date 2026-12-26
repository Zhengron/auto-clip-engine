from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime


class CreateTaskRequest(BaseModel):
    material_paths: List[str]
    script_text: str
    template_id: str
    reference_video: Optional[str] = None  # 样片路径 — 提取字幕样式用
    subtitle_style: Optional[dict] = None
    bgm_style: Optional[str] = None


class TaskResult(BaseModel):
    video_url: Optional[str] = None
    subtitle_url: Optional[str] = None
    cover_url: Optional[str] = None


class TaskResponse(BaseModel):
    task_id: str
    status: str
    progress: int = 0
    current_step: Optional[str] = None
    result: Optional[TaskResult] = None
    error: Optional[str] = None
    created_at: Optional[datetime] = None


class TaskListResponse(BaseModel):
    items: List[TaskResponse]
    total: int
    page: int
    page_size: int
