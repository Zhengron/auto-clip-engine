import os
from app.config import settings


def nas_path(relative_path: str) -> str:
    return os.path.join(settings.nas_mount_path, relative_path)


def nas_exists(relative_path: str) -> bool:
    return os.path.exists(nas_path(relative_path))
