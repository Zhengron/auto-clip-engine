from __future__ import annotations

import contextlib
import io
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Callable

from core.models import DigitalEmployee, now_iso


AUTO_CLIP_DIR = Path(r"D:\Codex\auto_clip")


def employee_definition() -> DigitalEmployee:
    return DigitalEmployee(
        id="clip_editor",
        name="剪辑岗位数字员工",
        role="short_video_clip_operator",
        summary="接收 SOP、素材和生成目标，自动完成短视频预处理、打码、模板组装和批量导出。",
        accepted_inputs=["SOP 文本", "本地素材目录", "模板类型", "生成数量", "执行阶段"],
        default_workflow=[
            "读取 SOP/Skill 规则",
            "检查素材池和模板参数",
            "预处理素材",
            "客户画面隐私打码",
            "按模板批量组装短视频",
            "登记输出视频产物",
        ],
        future_extensions=[
            "样片风格学习",
            "多行业模板库",
            "自动质检报告",
            "人工复核与反馈学习",
            "多账号发布排期",
        ],
    )


class Tee(io.TextIOBase):
    def __init__(self, callback: Callable[[str], None]):
        self.callback = callback

    def write(self, data: str) -> int:
        sys.__stdout__.write(data)
        sys.__stdout__.flush()
        self.callback(data)
        return len(data)

    def flush(self) -> None:
        sys.__stdout__.flush()


def run(task: dict[str, Any], update: Callable[[dict[str, Any]], None], log: Callable[[str], None]) -> dict[str, Any]:
    if not AUTO_CLIP_DIR.exists():
        raise RuntimeError(f"auto_clip not found: {AUTO_CLIP_DIR}")

    sys.path.insert(0, str(AUTO_CLIP_DIR))
    started = time.time()
    params = task.get("params", {})
    step = params.get("step", "assemble")
    count = int(params.get("count") or 3)
    template_type = params.get("template_type")
    template_type = int(template_type) if template_type in (1, 2, "1", "2") else None

    update({
        "status": "running",
        "progress": 5,
        "current_step": "准备剪辑岗位工作流",
        "started_at": now_iso(),
    })

    try:
        import pipeline  # type: ignore
        from config import OUTPUT_DIR  # type: ignore

        output_dir = Path(OUTPUT_DIR)
        before = snapshot_outputs(output_dir)
        stream = Tee(log)

        with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
            print(f"[platform] employee=clip_editor task={task['id']}")
            print(f"[platform] step={step} count={count} template_type={template_type or 'all'}")
            if task.get("skill_id"):
                print(f"[platform] skill={task['skill_id']}")

            if step == "full":
                update({"progress": 15, "current_step": "完整流程：预处理、打码、组装"})
                pipeline.full_pipeline(count=count, template_type=template_type)
            elif step == "preprocess":
                update({"progress": 30, "current_step": "预处理素材"})
                pipeline.step1_preprocess()
            elif step == "blur":
                update({"progress": 45, "current_step": "客户画面隐私打码"})
                pipeline.step2_blur()
            else:
                update({"progress": 55, "current_step": "模板组装成片"})
                pipeline.step3_assemble(count=count, template_type=template_type)

        artifacts = collect_new_outputs(output_dir, before)
        elapsed = round(time.time() - started, 1)
        update({
            "status": "completed",
            "progress": 100,
            "current_step": "完成",
            "artifacts": artifacts,
            "completed_at": now_iso(),
            "params": {**params, "processing_time": elapsed},
        })
        return {"artifacts": artifacts}
    except Exception:
        err = traceback.format_exc()
        log(err)
        update({
            "status": "failed",
            "progress": 100,
            "current_step": "失败",
            "error": err,
            "completed_at": now_iso(),
        })
        return {"error": err}


def snapshot_outputs(output_dir: Path) -> set[str]:
    if not output_dir.exists():
        return set()
    return {str(path.resolve()) for path in output_dir.rglob("*.mp4")}


def collect_new_outputs(output_dir: Path, before: set[str]) -> list[dict[str, Any]]:
    if not output_dir.exists():
        return []
    artifacts = []
    for path in sorted(output_dir.rglob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True):
        resolved = str(path.resolve())
        if resolved not in before:
            stat = path.stat()
            artifacts.append({
                "type": "video",
                "name": path.name,
                "path": resolved,
                "size_mb": round(stat.st_size / 1024 / 1024, 2),
                "created_at": now_iso(),
            })
    return artifacts
