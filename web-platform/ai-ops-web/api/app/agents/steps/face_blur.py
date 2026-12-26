"""Step: 人脸打码 — 客户人脸自动模糊，员工（手持设备）不打码。"""
import os
import logging
import cv2
import numpy as np
from app.agents.pipeline import PipelineContext, PipelineStatus

logger = logging.getLogger(__name__)

# 需要打码的素材目录关键词（客户出镜）
BLUR_CATEGORY_KEYS = ["打码", "客户"]


class FaceBlurStep:
    """检测人脸，区分员工（手持设备→不打码）和客户（打码）。"""

    async def execute(self, ctx: PipelineContext) -> PipelineContext:
        if not ctx.video_path or not os.path.exists(ctx.video_path):
            return ctx

        # 检查是否有需要打码的素材
        need_blur = any(
            any(k in s.get("category", "") or k in s.get("source_file", "")
                for k in BLUR_CATEGORY_KEYS)
            for s in (ctx.timeline or [])
        )
        if not need_blur:
            logger.info("[FaceBlur] 所有素材无需打码，跳过")
            return ctx

        logger.info("[FaceBlur] 开始人脸检测+打码...")
        output_dir = os.environ.get("OUTPUT_DIR", "data/outputs")
        blurred_path = os.path.join(output_dir, f"{ctx.task_id}_blurred.mp4")

        try:
            face_count, blurred_count = _blur_video(
                ctx.video_path, blurred_path,
                ctx.timeline or [],
            )
            if blurred_count > 0:
                ctx.video_path = blurred_path
                logger.info(f"[FaceBlur] 检测到 {face_count} 张人脸，打码 {blurred_count} 张（客户），"
                           f"{face_count - blurred_count} 张跳过（员工）")
            else:
                logger.info(f"[FaceBlur] 检测到 {face_count} 张人脸，均为员工，不打码")
        except Exception as e:
            logger.warning(f"[FaceBlur] 失败 ({e})，使用原始视频")

        return ctx


def _blur_video(input_path: str, output_path: str, timeline: list) -> tuple[int, int]:
    """逐帧检测人脸并打码。返回 (总人脸数, 已打码数)。"""
    cap = cv2.VideoCapture(input_path)
    if not cap.isOpened():
        raise RuntimeError(f"无法打开视频: {input_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    # 人脸检测器
    face_cascade = _get_face_cascade()
    if face_cascade is None:
        cap.release()
        raise RuntimeError("人脸检测模型不可用")

    # 构建"需要打码的素材文件"集合
    blur_sources = {
        s["source_file"]
        for s in timeline
        if any(k in s.get("category", "") or k in s.get("source_file", "")
               for k in BLUR_CATEGORY_KEYS)
    }
    # 时间线每段的来源文件 → 帧对应关系
    # 简化：逐帧判断当前帧属于哪个素材 → 决定是否打码
    frame_segment_map = _build_frame_map(timeline, fps)

    total_faces = 0
    blurred_faces = 0
    frame_idx = 0
    processed_every_n = max(1, int(fps / 3))  # 每 1/3 秒处理一帧，减少计算量

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        # 跳帧：关键帧检测
        if frame_idx % processed_every_n == 0:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1,
                                                   minNeighbors=5,
                                                   minSize=(60, 60))

            for (x, y, w, h) in faces:
                total_faces += 1

                # 判断当前帧属于哪个素材 → 是否在打码名单里
                seg = _find_segment(frame_idx, fps, frame_segment_map)
                source = seg.get("source_file", "") if seg else ""
                category = seg.get("category", "") if seg else ""

                should_blur = any(k in category or k in source for k in BLUR_CATEGORY_KEYS)
                if not should_blur:
                    continue  # 非打码目录，跳过

                # 检测人手里是否有设备（员工特征）
                has_equipment = _detect_equipment(frame, x, y, w, h)

                if has_equipment:
                    # 员工 → 不打码
                    continue

                # 客户 → 马赛克
                blurred_faces += 1
                _mosaic_face(frame, x, y, w, h)

        out.write(frame)
        frame_idx += 1

    cap.release()
    out.release()
    return total_faces, blurred_faces


def _get_face_cascade():
    """获取 OpenCV 人脸检测模型。"""
    # 优先用 OpenCV 自带的
    cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    if os.path.exists(cascade_path):
        return cv2.CascadeClassifier(cascade_path)
    # 备用路径
    alt_paths = [
        os.path.join(os.path.dirname(cv2.__file__), "data",
                     "haarcascade_frontalface_default.xml"),
    ]
    for p in alt_paths:
        if os.path.exists(p):
            return cv2.CascadeClassifier(p)
    return None


def _detect_equipment(frame, face_x, face_y, face_w, face_h) -> bool:
    """
    检测人脸下方区域是否有手持设备（相机/云台/操控台）。
    设备特征：高边缘密度 + 低肤色占比 + 暗色矩形区域。
    """
    h, w = frame.shape[:2]

    # 检测区域：人脸下方 0.3~1.5 倍脸高，左右扩展 0.5 倍脸宽
    roi_y1 = face_y + face_h
    roi_y2 = min(h, face_y + int(face_h * 2.5))
    roi_x1 = max(0, face_x - int(face_w * 0.5))
    roi_x2 = min(w, face_x + int(face_w * 1.5))

    roi_h = roi_y2 - roi_y1
    roi_w = roi_x2 - roi_x1
    if roi_h < 20 or roi_w < 20:
        return False

    roi = frame[roi_y1:roi_y2, roi_x1:roi_x2]

    # 1. 肤色检测 (HSV)
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    skin_mask = cv2.inRange(hsv, (0, 20, 70), (20, 170, 255))
    skin_ratio = cv2.countNonZero(skin_mask) / (roi_h * roi_w)

    # 2. 边缘密度 (Canny)
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    edge_ratio = cv2.countNonZero(edges) / (roi_h * roi_w)

    # 3. 暗色区域占比（设备通常偏暗）
    dark_mask = cv2.inRange(gray, 0, 80)
    dark_ratio = cv2.countNonZero(dark_mask) / (roi_h * roi_w)

    # 判断逻辑：
    # - 设备 = 高边缘 + 低肤色 + (可选暗色区域)
    # - 人手/衣服 = 高肤色 + 低边缘
    is_equipment = (
        edge_ratio > 0.08 and   # 明显边缘（设备轮廓）
        skin_ratio < 0.15 and   # 肤色占比低
        dark_ratio > 0.05       # 有暗色区域
    )

    return is_equipment


def _mosaic_face(frame, x, y, w, h):
    """对人脸区域做马赛克模糊。"""
    h_img, w_img = frame.shape[:2]
    # 扩展区域到整张脸+头发
    x1 = max(0, x - int(w * 0.1))
    y1 = max(0, y - int(h * 0.15))
    x2 = min(w_img, x + int(w * 1.1))
    y2 = min(h_img, y + int(h * 1.1))

    roi = frame[y1:y2, x1:x2]
    roi_h, roi_w = roi.shape[:2]
    if roi_h < 5 or roi_w < 5:
        return

    # 缩小再放大 → 马赛克效果
    small = cv2.resize(roi, (max(1, roi_w // 15), max(1, roi_h // 15)),
                       interpolation=cv2.INTER_LINEAR)
    mosaic = cv2.resize(small, (roi_w, roi_h), interpolation=cv2.INTER_NEAREST)
    frame[y1:y2, x1:x2] = mosaic


def _build_frame_map(timeline: list, fps: float) -> list:
    """构建每段素材的帧范围。"""
    frame_map = []
    cumulative = 0
    for evt in timeline:
        dur = evt.get("duration", 3)
        n_frames = int(dur * fps)
        frame_map.append({
            "start_frame": cumulative,
            "end_frame": cumulative + n_frames,
            "source_file": evt.get("source_file", ""),
            "category": _get_source_category(evt.get("source_file", "")),
        })
        cumulative += n_frames
    return frame_map


def _find_segment(frame_idx: int, fps: float, frame_map: list) -> dict | None:
    """根据帧号找对应的素材段。"""
    for seg in frame_map:
        if seg["start_frame"] <= frame_idx < seg["end_frame"]:
            return seg
    return frame_map[-1] if frame_map else None


def _get_source_category(path: str) -> str:
    """从素材路径提取分类标签（取父目录名）。"""
    return os.path.basename(os.path.dirname(path))
