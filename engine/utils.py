"""工具函数 - 处理 Windows 编码兼容性"""
import subprocess
import json
import os

def run_ff(cmd, timeout=120):
    """运行 ffmpeg/ffprobe 命令，处理 Windows GBK 编码问题"""
    return subprocess.run(
        cmd,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout
    )

def get_meta(video_path):
    """获取视频元数据（JSON）"""
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(video_path)
    ]
    result = run_ff(cmd, timeout=30)
    if result.returncode != 0 or not result.stdout:
        return None
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return None

def get_duration(video_path):
    """快速获取时长"""
    meta = get_meta(video_path)
    if meta:
        return float(meta.get("format", {}).get("duration", 3.0))
    return 3.0
