import os
import json
import uuid
from fastapi import APIRouter, Depends, UploadFile, File, Body
from typing import List, Optional
from app.api.deps import get_current_user
from app.models.user import User

router = APIRouter()

UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "data/uploads")
NAS_CONFIG_FILE = os.path.join("data", "nas_config.json")
ALLOWED_EXT = (".mp4", ".mov", ".avi", ".mkv", ".webm")


# ═══ 本地上传（UI选择 / 拖拽） ═══

@router.post("/upload")
async def upload_materials(
    files: List[UploadFile] = File(...),
    current_user: User = Depends(get_current_user),
):
    """真实文件上传：保存到磁盘，返回服务器端绝对路径。"""
    batch_id = str(uuid.uuid4())[:8]
    batch_dir = os.path.join(UPLOAD_DIR, batch_id)
    os.makedirs(batch_dir, exist_ok=True)

    saved = []
    for f in files:
        ext = os.path.splitext(f.filename or "")[1].lower()
        if ext not in ALLOWED_EXT:
            continue
        safe_name = f"{uuid.uuid4().hex[:8]}{ext}"
        dest = os.path.join(batch_dir, safe_name)
        with open(dest, "wb") as out:
            while chunk := await f.read(1024 * 1024):
                out.write(chunk)
        saved.append({"original_name": f.filename, "path": os.path.abspath(dest), "size": os.path.getsize(dest)})

    return {"batch_id": batch_id, "files": saved, "count": len(saved)}


@router.get("/")
async def list_materials(current_user: User = Depends(get_current_user)):
    """扫描上传目录，列出已上传素材。"""
    if not os.path.isdir(UPLOAD_DIR):
        return {"materials": []}
    materials = []
    for root, _, files in os.walk(UPLOAD_DIR):
        for f in files:
            if f.lower().endswith(ALLOWED_EXT):
                full = os.path.join(root, f)
                materials.append({"name": f, "path": os.path.abspath(full), "size": os.path.getsize(full)})
    return {"materials": materials, "count": len(materials)}


# ═══ NAS 挂载配置 + 浏览选择 ═══

def _load_nas_config() -> dict:
    if os.path.exists(NAS_CONFIG_FILE):
        try:
            with open(NAS_CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"nas_path": "", "label": ""}


def _save_nas_config(cfg: dict):
    os.makedirs(os.path.dirname(NAS_CONFIG_FILE), exist_ok=True)
    with open(NAS_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)


@router.get("/nas/config")
async def get_nas_config(current_user: User = Depends(get_current_user)):
    """获取当前 NAS 挂载配置。"""
    cfg = _load_nas_config()
    cfg["accessible"] = bool(cfg.get("nas_path") and os.path.isdir(cfg["nas_path"]))
    return cfg


@router.post("/nas/config")
async def set_nas_config(
    nas_path: str = Body(..., embed=True),
    label: str = Body("", embed=True),
    current_user: User = Depends(get_current_user),
):
    """设置 NAS 挂载路径（如 /mnt/nas/raw 或本地目录）。"""
    accessible = os.path.isdir(nas_path)
    cfg = {"nas_path": nas_path, "label": label, "accessible": accessible}
    _save_nas_config(cfg)
    if not accessible:
        return {**cfg, "warning": "路径不存在或不可访问，请确认 NAS 已挂载到该路径"}
    return cfg


@router.get("/nas/browse")
async def browse_nas(
    path: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    """浏览 NAS 目录，列出子目录和视频文件供直接选择（无需上传）。"""
    cfg = _load_nas_config()
    base = cfg.get("nas_path", "")
    if not base or not os.path.isdir(base):
        return {"error": "NAS 未配置或路径不可访问", "items": []}

    # 限制只能在 NAS 根路径内浏览（防目录穿越）
    target = os.path.abspath(path) if path else os.path.abspath(base)
    if not target.startswith(os.path.abspath(base)):
        target = os.path.abspath(base)

    if not os.path.isdir(target):
        return {"error": "目录不存在", "items": []}

    dirs, videos = [], []
    try:
        for entry in sorted(os.listdir(target)):
            full = os.path.join(target, entry)
            if os.path.isdir(full):
                dirs.append({"name": entry, "path": os.path.abspath(full), "type": "dir"})
            elif entry.lower().endswith(ALLOWED_EXT):
                videos.append({"name": entry, "path": os.path.abspath(full),
                               "type": "video", "size": os.path.getsize(full)})
    except PermissionError:
        return {"error": "无权限访问该目录", "items": []}

    parent = os.path.dirname(target) if os.path.abspath(target) != os.path.abspath(base) else None
    return {"current": target, "parent": parent, "dirs": dirs, "videos": videos}


# ═══ 本地目录扫描 — 自动分类素材/文案/样片 ═══

LOCAL_SCAN_CONFIG = os.path.join("data", "local_scan_config.json")

# Extension categories for auto-classification
VIDEO_EXT = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".mts", ".m2ts")
TEXT_EXT = (".txt", ".md", ".doc", ".docx", ".pdf", ".srt", ".ass")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
AUDIO_EXT = (".mp3", ".wav", ".aac", ".m4a", ".flac", ".ogg")


def _load_local_scan_config() -> dict:
    if os.path.exists(LOCAL_SCAN_CONFIG):
        try:
            with open(LOCAL_SCAN_CONFIG, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"scan_path": "", "label": ""}


def _save_local_scan_config(cfg: dict):
    os.makedirs(os.path.dirname(LOCAL_SCAN_CONFIG), exist_ok=True)
    with open(LOCAL_SCAN_CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)


@router.get("/local-config")
async def get_local_scan_config(current_user: User = Depends(get_current_user)):
    """获取本地扫描目录配置。"""
    cfg = _load_local_scan_config()
    cfg["accessible"] = bool(cfg.get("scan_path") and os.path.isdir(cfg["scan_path"]))
    return cfg


@router.post("/local-config")
async def set_local_scan_config(
    scan_path: str = Body(..., embed=True),
    label: str = Body("", embed=True),
    current_user: User = Depends(get_current_user),
):
    """设置本地素材目录路径。"""
    accessible = os.path.isdir(scan_path)
    cfg = {"scan_path": scan_path, "label": label, "accessible": accessible}
    _save_local_scan_config(cfg)
    if not accessible:
        return {**cfg, "warning": "路径不存在或不可访问"}
    return cfg


@router.post("/scan-local")
async def scan_local_directory(
    path: Optional[str] = Body(None, embed=True),
    current_user: User = Depends(get_current_user),
):
    """扫描本地目录，自动按类型分类所有文件。

    不要求严谨的文件夹结构——遍历所有子目录，根据扩展名自动归类：
      - sample_videos:  视频文件（候选样片/参考成品）
      - video_materials: 同上（与 sample_videos 相同列表，用户自行区分）
      - text_materials:  文案/脚本 (.txt .md .doc .docx .pdf .srt)
      - image_materials: 图片素材 (.png .jpg .jpeg .webp .bmp)
      - audio_materials: 音频/BGM (.mp3 .wav .aac .m4a)
      - other:           其他文件
    """
    # Resolve scan root: explicit path > saved config
    if path:
        scan_root = os.path.abspath(path)
    else:
        cfg = _load_local_scan_config()
        scan_root = cfg.get("scan_path", "")
        if scan_root:
            scan_root = os.path.abspath(scan_root)
        else:
            return {"error": "未提供扫描路径，也未保存过本地目录配置", "categories": {}}

    if not os.path.isdir(scan_root):
        return {"error": f"路径不存在或不可访问: {scan_root}", "categories": {}}

    # Category buckets
    buckets = {
        "sample_videos": [],
        "video_materials": [],
        "text_materials": [],
        "image_materials": [],
        "audio_materials": [],
        "other": [],
    }

    total_size = 0
    file_count = 0

    try:
        for root, dirs, files in os.walk(scan_root):
            # Skip hidden dirs and common non-asset dirs
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__", ".git")]
            for f in files:
                if f.startswith("."):
                    continue
                full = os.path.join(root, f)
                try:
                    fsize = os.path.getsize(full)
                except OSError:
                    fsize = 0

                ext = os.path.splitext(f)[1].lower()
                rel_path = os.path.relpath(full, scan_root)
                entry = {
                    "name": f,
                    "path": os.path.abspath(full),
                    "relative_path": rel_path,
                    "size": fsize,
                }

                if ext in VIDEO_EXT:
                    # Add metadata for quick preview
                    entry["type"] = "video"
                    buckets["sample_videos"].append(entry)
                    buckets["video_materials"].append(entry)
                elif ext in TEXT_EXT:
                    entry["type"] = "text"
                    buckets["text_materials"].append(entry)
                elif ext in IMAGE_EXT:
                    entry["type"] = "image"
                    buckets["image_materials"].append(entry)
                elif ext in AUDIO_EXT:
                    entry["type"] = "audio"
                    buckets["audio_materials"].append(entry)
                else:
                    entry["type"] = "other"
                    buckets["other"].append(entry)

                total_size += fsize
                file_count += 1

    except PermissionError as e:
        return {"error": f"无权限访问: {e}", "categories": buckets}

    # Summary
    return {
        "scan_root": scan_root,
        "total_files": file_count,
        "total_size_mb": round(total_size / (1024 * 1024), 1),
        "categories": {
            "sample_videos": {
                "label": "样片/参考成品（候选）",
                "count": len(buckets["sample_videos"]),
                "files": buckets["sample_videos"],
                "hint": "所有视频文件。请从中指定哪一个是参考样片，其余为素材。",
            },
            "video_materials": {
                "label": "视频素材",
                "count": len(buckets["video_materials"]),
                "files": buckets["video_materials"],
            },
            "text_materials": {
                "label": "文案/脚本素材",
                "count": len(buckets["text_materials"]),
                "files": buckets["text_materials"],
            },
            "image_materials": {
                "label": "图片素材",
                "count": len(buckets["image_materials"]),
                "files": buckets["image_materials"],
            },
            "audio_materials": {
                "label": "音频/BGM素材",
                "count": len(buckets["audio_materials"]),
                "files": buckets["audio_materials"],
            },
            "other": {
                "label": "其他文件",
                "count": len(buckets["other"]),
                "files": buckets["other"],
            },
        },
    }


@router.get("/read-text")
async def read_text_file(
    path: str,
    max_chars: int = 5000,
    current_user: User = Depends(get_current_user),
):
    """读取文本文件内容预览（文案/脚本等）。"""
    if not os.path.isfile(path):
        return {"error": "文件不存在", "path": path}

    ext = os.path.splitext(path)[1].lower()
    if ext not in TEXT_EXT:
        return {"error": f"不支持的文件类型: {ext}", "path": path}

    # Safety: prevent reading files outside reasonable scope
    abs_path = os.path.abspath(path)
    try:
        fsize = os.path.getsize(abs_path)
    except OSError:
        return {"error": "无法读取文件", "path": abs_path}

    if fsize > 10 * 1024 * 1024:  # 10MB cap
        return {"error": "文件过大（>10MB）", "path": abs_path, "size": fsize}

    content = None

    # Word 文档优先用专用解析器
    if ext in (".docx",):
        content = _read_docx(abs_path, max_chars)
    elif ext in (".doc",):
        content = _read_doc(abs_path, max_chars)

    # 纯文本文件（含 .txt .md .srt .ass）
    if content is None:
        encodings = ["utf-8", "gbk", "gb2312", "utf-16"]
        for enc in encodings:
            try:
                with open(abs_path, "r", encoding=enc) as f:
                    content = f.read(max_chars)
                break
            except (UnicodeDecodeError, Exception):
                continue

    if content is None:
        return {"error": "无法解码文件，请确认文件编码或格式", "path": abs_path}

    return {
        "path": abs_path,
        "name": os.path.basename(abs_path),
        "size": fsize,
        "content": content,
        "truncated": fsize > max_chars * 4,
    }


def _read_docx(filepath: str, max_chars: int) -> str | None:
    """Extract text from .docx file."""
    try:
        from docx import Document
        doc = Document(filepath)
        text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        return text[:max_chars] if text else None
    except Exception:
        return None


def _read_doc(filepath: str, max_chars: int) -> str | None:
    """Extract text from legacy .doc binary using UTF-16LE scan."""
    try:
        import re
        with open(filepath, "rb") as f:
            data = f.read()
        # .doc stores text in UTF-16LE
        text = data.decode("utf-16-le", errors="ignore")
        # Remove control chars but keep newlines
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", text)
        # Extract meaningful Chinese/ASCII text blocks
        blocks = re.findall(
            r"[一-鿿　-〿＀-￯"
            r"a-zA-Z0-9\s\.\,\;\:\!\?\n\r\-\+\d"
            r"\(\)\[\]【】《》（）、。，；：！？…—·\"\'＃％＆＠＠]+",
            text,
        )
        # Filter: keep blocks with at least 2 Chinese chars or meaningful length
        good = []
        for b in blocks:
            b = b.strip()
            if not b:
                continue
            # Count Chinese chars
            cjk = sum(1 for c in b if "一" <= c <= "鿿")
            if cjk >= 2 or len(b) > 10:
                good.append(b)
        result = "\n".join(good)
        return result[:max_chars] if result.strip() else None
    except Exception:
        return None
