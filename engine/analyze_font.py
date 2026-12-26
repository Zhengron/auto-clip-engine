"""
样片字体/文字深度分析
提取：字号、位置、颜色、排版样式
"""
import subprocess, os, json, sys
import numpy as np
from PIL import Image, ImageFilter, ImageStat

os.makedirs("temp/font_analysis", exist_ok=True)

SAMPLES = {
    "type1": "D:/ClaudeCode/material/样片/type_1_sample_01.mp4",
    "type2": "D:/ClaudeCode/material/样片/type_2_sample_02.mp4",
}

def extract_keyframe(path, timestamp, label):
    """提取指定时间点的帧"""
    out = f"temp/font_analysis/{label}.png"
    subprocess.run(
        ["ffmpeg", "-y", "-ss", str(timestamp), "-i", path,
         "-vframes", "1", "-q:v", "1", out],
        capture_output=True, encoding="utf-8", errors="replace",
    )
    return out if os.path.exists(out) else None

def analyze_frame(frame_path):
    """
    分析帧中的文字特征
    返回: {position_y_pct, font_size_px, color_hex, box_style, text_area_pct}
    """
    img = Image.open(frame_path).convert("RGB")
    arr = np.array(img)
    h, w = arr.shape[:2]

    # 转为灰度
    gray = np.mean(arr, axis=2)

    # 在画面上部区域扫描文字（文字的灰度值极端，且边缘清晰）
    # 文字通常在 top 10%-35% 区域
    top_region = gray[int(h * 0.08):int(h * 0.40), :]

    # 检测高对比度的像素群（白字黑底或黑字白底）
    # 文字通常比周围亮很多或暗很多
    mean_val = np.mean(top_region)
    bright_mask = top_region > mean_val + 60  # 亮文字
    dark_mask = top_region < mean_val - 60    # 暗文字

    text_pixels_bright = np.sum(bright_mask)
    text_pixels_dark = np.sum(dark_mask)

    # 文字颜色
    if text_pixels_bright > text_pixels_dark:
        text_color = "white_on_dark"
        text_mask = bright_mask
    else:
        text_color = "dark_on_light"
        text_mask = dark_mask

    # 找文字区域的行范围
    rows_with_text = np.any(text_mask, axis=1)
    text_rows = np.where(rows_with_text)[0]

    if len(text_rows) < 5:
        return {"status": "no_text_detected", "frame": frame_path}

    text_top_rel = (int(h * 0.08) + text_rows[0]) / h
    text_bottom_rel = (int(h * 0.08) + text_rows[-1]) / h
    text_height_px = text_rows[-1] - text_rows[0]

    # 文字区域大约能容纳多少行
    # 中文字符高度约等于字号
    estimated_font_size = text_height_px  # 如果是单行文字

    # 如果文字高度超过 80px，可能是多行
    if text_height_px > w * 0.12:
        estimated_font_size = text_height_px / 2  # 估计两行

    # 采样文字颜色
    text_pixels = np.where(text_mask)
    if len(text_pixels[0]) > 0:
        sample_idx = np.random.choice(len(text_pixels[0]), min(100, len(text_pixels[0])))
        sample_colors = arr[
            int(h * 0.08) + text_pixels[0][sample_idx],
            text_pixels[1][sample_idx],
        ]
        avg_color = np.mean(sample_colors, axis=0).astype(int)
    else:
        avg_color = [255, 255, 255]

    # 检测背景框
    # 在文字区域外围检查是否有半透明黑色框
    if text_rows[0] > 5:
        bg_sample = arr[
            int(h * 0.08) + text_rows[0] - 3 : int(h * 0.08) + text_rows[-1] + 3,
            :,
        ]
        bg_std = np.std(bg_sample)
        has_box = bg_std < 40  # 低方差说明是均匀背景（有框）
    else:
        has_box = False

    return {
        "status": "text_found",
        "frame_size": f"{w}x{h}",
        "text_top_pct": round(text_top_rel * 100, 1),
        "text_bottom_pct": round(text_bottom_rel * 100, 1),
        "text_height_px": text_height_px,
        "est_font_size_px": round(estimated_font_size),
        "font_size_pct_of_width": round(estimated_font_size / w * 100, 1),
        "text_color": text_color,
        "avg_text_rgb": f"rgb({avg_color[0]},{avg_color[1]},{avg_color[2]})",
        "has_background_box": has_box,
        "text_area_px": int(np.sum(text_mask)),
    }


# 在关键时间点提取帧并分析
# 基于之前的结构分析，文字出现在这些时间点：
checkpoints = {
    "type1": [0.5, 2.0, 4.0, 5.5, 8.5],
    "type2": [0.5, 2.5, 5.0, 7.5, 9.0],
}

print("=" * 60)
print("  样片字体深度分析")
print("=" * 60)

all_results = {}

for stype, path in SAMPLES.items():
    print(f"\n--- {stype} ---")
    all_results[stype] = []

    for ts in checkpoints[stype]:
        label = f"{stype}_t{ts}"
        frame = extract_keyframe(path, ts, label)
        if not frame:
            continue

        result = analyze_frame(frame)
        all_results[stype].append(result)

        if result["status"] == "text_found":
            print(f"  @{ts:.1f}s: "
                  f"pos={result['text_top_pct']}%-{result['text_bottom_pct']}%, "
                  f"h={result['text_height_px']}px, "
                  f"font~{result['est_font_size_px']}px "
                  f"({result['font_size_pct_of_width']}% width), "
                  f"color={result['text_color']}, "
                  f"box={result['has_background_box']}")
        else:
            print(f"  @{ts:.1f}s: 未检测到明显文字")

# 汇总
print(f"\n{'='*60}")
print("  汇总")
print(f"{'='*60}")

for stype, results in all_results.items():
    text_results = [r for r in results if r["status"] == "text_found"]
    if text_results:
        avg_font_pct = np.mean([r["font_size_pct_of_width"] for r in text_results])
        avg_top = np.mean([r["text_top_pct"] for r in text_results])
        box_ratio = sum(1 for r in text_results if r["has_background_box"]) / len(text_results)
        print(f"\n{stype}:")
        print(f"  平均字号: {avg_font_pct:.1f}% 画面宽度 "
              f"(在1080w输出中 ≈ {int(1080*avg_font_pct/100)}px)")
        print(f"  平均位置: 顶部 {avg_top:.1f}% 处")
        print(f"  有背景框: {box_ratio:.0%}")
        print(f"  文字颜色: {text_results[0]['text_color']}")
