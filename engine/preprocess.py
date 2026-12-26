"""
素材预处理 — 根据文件夹名决定处理策略（不再检测元数据旋转）

子目录 → 策略:
  vertical → 直接缩放 1080×1920
  rotate_ccw → transpose=2 + 缩放
  horizontal → 模糊填充（中央清晰+背景模糊）
"""
import os, sys, json, shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import *
from utils import run_ff

TARGET_W = OUTPUT_WIDTH
TARGET_H = OUTPUT_HEIGHT

def scan_raw_footage():
    """
    扫描素材，按 (category, orientation_strategy, file_path) 组织
    orientation_strategy: 'vertical' | 'rotate_ccw' | 'horizontal'
    """
    footage = []
    for cat_key, cat_dir in CATEGORIES.items():
        cat_path = os.path.join(RAW_DIR, cat_dir)
        if not os.path.exists(cat_path):
            continue
        for sub_name, strategy in ORIENTATION_DIRS.items():
            sub_path = os.path.join(cat_path, sub_name)
            if not os.path.exists(sub_path):
                continue
            for ext in ["*.mp4", "*.MP4", "*.mov", "*.MOV"]:
                for f in Path(sub_path).glob(ext):
                    footage.append((cat_key, strategy, str(f)))
    return footage

def get_duration(video_path):
    """获取时长"""
    cmd = ["ffprobe", "-v", "quiet", "-print_format", "json",
           "-show_format", str(video_path)]
    r = run_ff(cmd, timeout=15)
    if r.returncode == 0:
        try:
            return float(json.loads(r.stdout)["format"]["duration"])
        except:
            pass
    return 0

def preprocess_one(video_path, output_path, strategy):
    """预处理单个视频"""
    dur = get_duration(video_path)
    if dur < 0.5:
        return False, "太短"

    if strategy == "vertical":
        # vertical：直接缩放
        vf = f"scale={TARGET_W}:{TARGET_H}:flags=lanczos,fps={OUTPUT_FPS}"
        cmd = ["ffmpeg", "-y", "-i", video_path, "-vf", vf,
               "-c:v", OUTPUT_CODEC, "-crf", str(OUTPUT_CRF),
               "-preset", "fast", "-an", "-threads", "2", output_path]

    elif strategy == "rotate_ccw":
        # 逆时针转90°再缩放
        vf = f"transpose=2,scale={TARGET_W}:{TARGET_H}:flags=lanczos,fps={OUTPUT_FPS}"
        cmd = ["ffmpeg", "-y", "-i", video_path, "-vf", vf,
               "-c:v", OUTPUT_CODEC, "-crf", str(OUTPUT_CRF),
               "-preset", "fast", "-an", "-threads", "2", output_path]

    elif strategy == "horizontal":
        # 横拍：模糊填充
        fc = (
            f"[0:v]split[clear][blur];"
            f"[blur]scale={TARGET_W}:{TARGET_H}:force_original_aspect_ratio=increase,"
            f"crop={TARGET_W}:{TARGET_H},boxblur=25:25[bg];"
            f"[clear]scale={TARGET_W}:{TARGET_H}:force_original_aspect_ratio=decrease[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,"
            f"fps={OUTPUT_FPS}[out]"
        )
        cmd = ["ffmpeg", "-y", "-i", video_path, "-filter_complex", fc,
               "-map", "[out]", "-c:v", OUTPUT_CODEC, "-crf", str(OUTPUT_CRF),
               "-preset", "fast", "-an", "-threads", "2", output_path]
    else:
        return False, f"未知策略: {strategy}"

    try:
        r = run_ff(cmd, timeout=120)
        ok = r.returncode == 0 and os.path.exists(output_path)
        return ok, f"{strategy} {dur:.1f}s" if ok else r.stderr[-100:]
    except Exception as e:
        return False, str(e)

def preprocess_all(max_workers=4):
    print("\n" + "=" * 60)
    print("  素材预处理 — 按文件夹方向")
    print(f"  vertical→缩放 | 需转90°→旋转 | horizontal→模糊填充")
    print("=" * 60)

    footage = scan_raw_footage()
    total = len(footage)
    print(f"\n素材: {total} 段")

    # 按策略统计
    from collections import Counter
    strat_counts = Counter(s for _, s, _ in footage)
    for s, c in strat_counts.items():
        print(f"  {s}: {c}")

    if os.path.exists(PROCESSED_DIR):
        shutil.rmtree(PROCESSED_DIR)

    tasks = []
    for cat_key, strategy, filepath in footage:
        out_dir = os.path.join(PROCESSED_DIR, cat_key)
        os.makedirs(out_dir, exist_ok=True)
        stem = Path(filepath).stem
        out_path = os.path.join(out_dir, f"{stem}_processed.mp4")
        tasks.append((filepath, out_path, strategy))

    success, failed = 0, 0
    print(f"\n处理中 ({max_workers} 线程)...")

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {ex.submit(preprocess_one, s, d, st): (s, d, st)
                   for s, d, st in tasks}
        for i, f in enumerate(as_completed(futures)):
            src, dst, st = futures[f]
            name = os.path.basename(src)
            try:
                ok, msg = f.result()
            except Exception as e:
                ok, msg = False, str(e)
            if ok:
                success += 1
            else:
                failed += 1
            if (i + 1) % 30 == 0 or not ok:
                print(f"  [{i+1}/{total}] {'v' if ok else 'x'} [{st}] {name[:50]}")
            if not ok:
                print(f"       {str(msg)[:100]}")

    print(f"\n完成: {success} 成功, {failed} 失败, 共 {total}")
    return success > 0

if __name__ == "__main__":
    preprocess_all()
