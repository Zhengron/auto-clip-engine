"""测试各种素材类型的预处理效果"""
import subprocess, os, json, glob, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from preprocess import get_video_meta, classify_source, build_filter_chain, preprocess_video

os.makedirs("temp/test_preprocess", exist_ok=True)

samples = []

c_files = glob.glob("D:/ClaudeCode/material/素材/*/C00[0-9][0-9].MP4")
if c_files:
    samples.append(("C系列横拍", c_files[0]))

iphone_files = glob.glob("D:/ClaudeCode/material/素材/*/2025-07-29*.mov")
if iphone_files:
    samples.append(("iPhone竖拍_旋转-90", iphone_files[0]))

dji_files = glob.glob("D:/ClaudeCode/material/素材/*/DJI_*.MP4")
if dji_files:
    samples.append(("DJI竖拍_无旋转", dji_files[0]))

k4_files = glob.glob("D:/ClaudeCode/material/素材/*/2026-05-15*.mov")
if k4_files:
    samples.append(("4K竖拍", k4_files[0]))

mm_files = glob.glob("D:/ClaudeCode/material/素材/*/mmexport*.mp4")
if mm_files:
    samples.append(("微信导出", mm_files[0]))

for label, path in samples:
    print("")
    print("=" * 50)
    print(f"  {label}")
    print(f"  {os.path.basename(path)}")
    print("=" * 50)

    meta = get_video_meta(path)
    dw, dh, orient = classify_source(meta)
    filter_chain, _ = build_filter_chain(meta)

    print(f"  编码尺寸: {meta['width']}x{meta['height']}")
    print(f"  旋转: {meta['rotation']} deg")
    print(f"  显示尺寸: {dw}x{dh} ({dw/dh:.3f})")
    print(f"  方向: {orient}  帧率: {meta['fps']:.1f}")
    print(f"  滤镜链: {filter_chain[:200]}")

    out = os.path.join("temp/test_preprocess", label.replace(" ", "_") + ".mp4")
    ok, msg = preprocess_video(path, out)
    print(f"  结果: {'OK' if ok else 'FAIL'} — {msg}")

    if ok:
        r = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", out],
            capture_output=True, encoding="utf-8", errors="replace",
        )
        d = json.loads(r.stdout)
        vs = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
        if vs:
            ar = vs["width"] / vs["height"]
            issues = []
            if vs["width"] > vs["height"]:
                issues.append("horizontal!")
            if abs(ar - 0.5625) > 0.05:
                issues.append(f"宽高比异常({ar:.3f})")
            flag = " *** " + " ".join(issues) if issues else " OK"
            print(f"  输出: {vs['width']}x{vs['height']} ({ar:.3f}){flag}")
