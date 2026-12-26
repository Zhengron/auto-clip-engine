"""
样片字体分析 v2 — 用帧间差分分离静态文字叠加层

原理：文字叠加在多个连续帧中保持静止，而视频内容在运动
通过比较连续帧，可以分离出静止的文字层
"""
import subprocess, os, json, sys
import numpy as np
from PIL import Image

os.makedirs("temp/font_v2", exist_ok=True)

SAMPLES = {
    "type1": "D:/ClaudeCode/material/样片/type_1_sample_01.mp4",
    "type2": "D:/ClaudeCode/material/样片/type_2_sample_02.mp4",
}

def extract_frames(path, start_t, count=5):
    """提取连续帧（间隔 0.2s）"""
    frames = []
    for i in range(count):
        t = start_t + i * 0.2
        out = f"temp/font_v2/{os.path.basename(path)[:6]}_t{t:.1f}.png"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(t), "-i", path,
             "-vframes", "1", out],
            capture_output=True, encoding="utf-8", errors="replace",
        )
        if os.path.exists(out):
            frames.append((t, Image.open(out).convert("L")))
    return frames

def detect_static_text(frames):
    """
    帧间差分法检测静止文字
    连续帧中变化小的区域 = 可能是静态文字叠加
    """
    if len(frames) < 3:
        return None

    arrs = [np.array(f) for _, f in frames]
    h, w = arrs[0].shape

    # 计算帧间差异
    diffs = []
    for i in range(len(arrs) - 1):
        diff = np.abs(arrs[i].astype(float) - arrs[i + 1].astype(float))
        diffs.append(diff)

    # 平均差异图
    avg_diff = np.mean(diffs, axis=0)

    # 差异小的区域 = 静态区域（可能是文字）
    static_mask = avg_diff < 15  # 阈值：差异小于15的像素

    # 但同时要排除完全静止的背景（比如整个画面都不动）
    # 通过检查是否有明显的运动区域来区分
    has_motion = np.sum(avg_diff > 30) > (h * w * 0.1)  # 至少10%的像素在运动

    if not has_motion:
        return {"status": "scene_too_static"}

    # 在画面上部查找静态文字
    # 文字通常在 top 5%-40%
    for y_start_pct, y_end_pct, label in [
        (0.05, 0.20, "顶部"),
        (0.10, 0.35, "上部"),
        (0.35, 0.65, "中部"),
        (0.60, 0.90, "下部"),
        (0.80, 0.95, "底部"),
    ]:
        y1, y2 = int(h * y_start_pct), int(h * y_end_pct)
        zone = static_mask[y1:y2, :]

        # 计算该区域中连续静态像素的比例
        static_ratio = np.sum(zone) / zone.size

        if static_ratio > 0.15:  # 超过15%的像素是静态的
            # 找到静态像素的行范围
            rows_static = np.mean(zone.astype(float), axis=1) > 0.15
            static_rows = np.where(rows_static)[0]

            if len(static_rows) >= 8:  # 至少8行连续静态
                actual_y1 = y1 + static_rows[0]
                actual_y2 = y1 + static_rows[-1]
                text_h = actual_y2 - actual_y1

                # 在当前帧中采样文字区域的颜色
                sample_frame = arrs[len(arrs)//2]
                text_region = sample_frame[actual_y1:actual_y2, :]
                text_pixels = text_region[static_mask[actual_y1:actual_y2, :]]

                if len(text_pixels) > 20:
                    avg_brightness = np.mean(text_pixels)
                    is_white = avg_brightness > 128

                    return {
                        "status": "text_detected",
                        "zone": label,
                        "y_pct": round(actual_y1 / h * 100, 1),
                        "y_end_pct": round(actual_y2 / h * 100, 1),
                        "text_h_px": text_h,
                        "text_h_pct_of_h": round(text_h / h * 100, 1),
                        "est_font_px": text_h,  # 单行字约等于高度
                        "font_pct_of_w": round(text_h / w * 100, 1),
                        "brightness": round(avg_brightness, 1),
                        "is_white_text": is_white,
                        "static_ratio": round(static_ratio * 100, 1),
                    }

    return {"status": "no_static_text_found"}


print("=" * 60)
print("  样片文字分析 v2 — 帧间差分")
print("=" * 60)

for stype, path in SAMPLES.items():
    print(f"\n--- {stype} ---")

    # 在多个时间窗口检测
    check_times = [0.3, 1.5, 3.0, 5.0, 7.0, 8.5]
    for t in check_times:
        frames = extract_frames(path, t, count=5)
        result = detect_static_text(frames)

        if result["status"] == "text_detected":
            print(f"  @{t:.1f}s [{result['zone']}]: "
                  f"y={result['y_pct']}%-{result['y_end_pct']}%, "
                  f"h={result['text_h_px']}px "
                  f"({result['font_pct_of_w']}% width), "
                  f"bright={result['brightness']}, "
                  f"color={'白字' if result['is_white_text'] else '黑字'}, "
                  f"static={result['static_ratio']}%")
        elif result["status"] == "scene_too_static":
            pass  # 场景太静止，跳过
        else:
            pass  # 没检测到

print("\n分析完成。检查 temp/font_v2/ 中的帧截图可手动验证。")
