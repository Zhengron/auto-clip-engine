from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os
from app.config import settings
from app.database import engine, Base
from app.api import auth, tasks, templates, materials, sop, dashboard

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Douyin AI Ops",
    version="0.1.0",
    docs_url="/docs" if settings.environment == "development" else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/auth", tags=["Auth"])
app.include_router(tasks.router, prefix="/api/tasks", tags=["Tasks"])
app.include_router(templates.router, prefix="/api/templates", tags=["Templates"])
app.include_router(materials.router, prefix="/api/materials", tags=["Materials"])
app.include_router(sop.router, prefix="/api/sop", tags=["SOP"])
app.include_router(dashboard.router, prefix="/api/dashboard", tags=["Dashboard"])


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "0.1.0"}


# 生成的成品视频静态目录（开发环境直接可播放，生产由 Nginx 接管）
_output_dir = os.environ.get("OUTPUT_DIR", "data/outputs")
os.makedirs(_output_dir, exist_ok=True)
app.mount("/outputs", StaticFiles(directory=_output_dir), name="outputs")
