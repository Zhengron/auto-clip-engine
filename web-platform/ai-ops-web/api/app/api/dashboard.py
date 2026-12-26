from fastapi import APIRouter

router = APIRouter()


@router.get("/stats")
async def dashboard_stats():
    return {
        "total_tasks": 0,
        "completed_tasks": 0,
        "failed_tasks": 0,
        "total_duration": 0,
        "avg_processing_time": 0,
    }


@router.get("/trends")
async def dashboard_trends():
    return {"daily": [], "weekly": []}
