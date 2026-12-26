"""FFmpeg/ffprobe helpers — robust, no GPU, no MoviePy version coupling."""
import json
import os
import subprocess
import shutil
import tempfile


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def get_video_metadata(filepath: str) -> dict:
    """Read real video metadata via ffprobe."""
    if not os.path.exists(filepath):
        return {"duration": 0.0, "resolution": "0x0", "fps": 0.0, "exists": False}
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_format", "-show_streams", filepath],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
        data = json.loads(out.stdout)
        vstream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
        duration = float(data.get("format", {}).get("duration", 0) or 0)
        width = vstream.get("width", 0)
        height = vstream.get("height", 0)
        fps_str = vstream.get("r_frame_rate", "0/1")
        try:
            num, den = fps_str.split("/")
            fps = float(num) / float(den) if float(den) else 0.0
        except Exception:
            fps = 0.0
        return {
            "duration": duration,
            "resolution": f"{width}x{height}",
            "width": width, "height": height,
            "fps": round(fps, 2),
            "exists": True,
        }
    except Exception as e:
        return {"duration": 0.0, "resolution": "0x0", "fps": 0.0, "exists": True, "error": str(e)}


def extract_clip(src: str, start: float, end: float, out_path: str,
                 target_w: int = 1080, target_h: int = 1920, fps: int = 30) -> bool:
    """Extract a subclip, re-encode to uniform vertical format for clean concat."""
    duration = max(0.1, end - start)
    # Scale + pad to target portrait canvas (1080x1920), centered
    vf = (
        f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
        f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,"
        f"fps={fps}"
    )
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(start), "-i", src, "-t", str(duration),
             "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "23",
             "-c:a", "aac", "-ar", "44100", "-ac", "2",
             "-pix_fmt", "yuv420p", out_path],
            capture_output=True, timeout=300, check=True,
        )
        return os.path.exists(out_path)
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"extract_clip failed for {src}: {e.stderr.decode(errors='replace')[:300]}")


def concat_clips(clip_paths: list, out_path: str) -> bool:
    """Concatenate uniformly-encoded clips via concat demuxer."""
    if not clip_paths:
        raise RuntimeError("No clips to concatenate")
    list_file = out_path + ".txt"
    with open(list_file, "w", encoding="utf-8") as f:
        for p in clip_paths:
            f.write(f"file '{os.path.abspath(p)}'\n")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_file,
             "-c", "copy", out_path],
            capture_output=True, timeout=300, check=True,
        )
        return os.path.exists(out_path)
    finally:
        if os.path.exists(list_file):
            os.remove(list_file)


def add_bgm(video_path: str, bgm_path: str, out_path: str, bgm_volume: float = 0.3) -> bool:
    """Mix background music under the original audio."""
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", video_path, "-i", bgm_path,
             "-filter_complex",
             f"[1:a]volume={bgm_volume}[bg];[0:a][bg]amix=inputs=2:duration=first[a]",
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
             "-shortest", out_path],
            capture_output=True, timeout=300, check=True,
        )
        return os.path.exists(out_path)
    except subprocess.CalledProcessError:
        # If mixing fails (e.g. no audio track), just copy original
        shutil.copy(video_path, out_path)
        return True


def burn_subtitles(video_path: str, srt_path: str, out_path: str, style: dict = None) -> bool:
    """Burn SRT subtitles into the video with FFmpeg subtitles filter."""
    style = style or {}
    font = style.get("font", "PingFang SC")
    font_size = style.get("font_size", "16")
    primary = style.get("color", "#FFFFFF").lstrip("#")
    # FFmpeg ASS color is &HBBGGRR
    if len(primary) == 6:
        ass_color = f"&H{primary[4:6]}{primary[2:4]}{primary[0:2]}"
    else:
        ass_color = "&HFFFFFF"
    srt_escaped = srt_path.replace("\\", "/").replace(":", "\\:")
    force_style = f"FontName={font},FontSize={font_size},PrimaryColour={ass_color},Outline=2,Shadow=1,Alignment=2"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", video_path,
             "-vf", f"subtitles='{srt_escaped}':force_style='{force_style}'",
             "-c:a", "copy", out_path],
            capture_output=True, timeout=300, check=True,
        )
        return os.path.exists(out_path)
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"burn_subtitles failed: {e.stderr.decode(errors='replace')[:300]}")


def detect_scenes(video_path: str, threshold: float = 0.4) -> list:
    """Detect scene cuts via ffmpeg scene filter. Returns list of (start, end) tuples."""
    meta = get_video_metadata(video_path)
    total = meta.get("duration", 0)
    if total <= 0:
        return []
    try:
        out = subprocess.run(
            ["ffmpeg", "-i", video_path, "-filter:v",
             f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
        # Parse pts_time from showinfo on stderr
        cuts = [0.0]
        for line in out.stderr.split("\n"):
            if "pts_time:" in line:
                try:
                    t = float(line.split("pts_time:")[1].split()[0])
                    cuts.append(t)
                except Exception:
                    pass
        cuts.append(total)
        cuts = sorted(set(cuts))
        segments = [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1) if cuts[i + 1] - cuts[i] > 0.5]
        return segments if segments else [(0.0, total)]
    except Exception:
        return [(0.0, total)]


def extract_keyframes(video_path: str, interval: float = 2.0, output_dir: str = None) -> list:
    """Extract key frames at regular intervals for visual analysis.

    Returns list of dicts: {path, time_sec, width, height}
    """
    import os as _os
    if not output_dir:
        output_dir = tempfile.mkdtemp(prefix="keyframes_")

    meta = get_video_metadata(video_path)
    total = meta.get("duration", 0)
    if total <= 0:
        return []

    frames = []
    t = interval / 2  # start at half-interval to avoid black opening frames
    idx = 0
    while t < total:
        out_path = _os.path.join(output_dir, f"frame_{idx:04d}.png")
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-ss", str(t), "-i", video_path,
                 "-vframes", "1", "-q:v", "2", out_path],
                capture_output=True, timeout=30, check=True,
            )
            if _os.path.exists(out_path):
                frames.append({
                    "path": out_path,
                    "time_sec": round(t, 2),
                    "width": meta.get("width", 0),
                    "height": meta.get("height", 0),
                })
            idx += 1
        except subprocess.CalledProcessError:
            pass
        t += interval

    return frames


def _tesseract_available() -> bool:
    return shutil.which("tesseract") is not None or _find_tesseract_exe() is not None


def _find_tesseract_exe() -> str | None:
    """Locate tesseract.exe — check PATH first, then common install locations."""
    in_path = shutil.which("tesseract")
    if in_path:
        return in_path
    # Common Windows install paths
    candidates = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


def _get_tessdata_dir() -> str:
    """Resolve tessdata directory — project-local first, then system."""
    import app
    app_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(app.__file__))))
    local_tessdata = os.path.join(app_dir, "data", "tessdata")
    if os.path.isdir(local_tessdata) and os.listdir(local_tessdata):
        return local_tessdata
    # Fall back to Tesseract default
    return None


def analyze_subtitle_style(video_path: str) -> dict:
    """Analyze burned-in subtitle style from a video using OCR + image sampling.

    Returns:
        {
            "detected": true/false,
            "method": "ocr" | "heuristic",
            "position": "bottom-center" | "top-center" | "center" | "unknown",
            "font_size_estimate": 48,
            "primary_color": "#FFFFFF",
            "outline_color": "#000000",
            "outline_detected": true/false,
            "sample_texts": ["extracted text line 1", ...],
            "confidence": 0.0-1.0,
        }
    """
    result = {
        "detected": False,
        "method": "heuristic",
        "position": "bottom-center",
        "font_size_estimate": 48,
        "primary_color": "#FFFFFF",
        "outline_color": "#000000",
        "outline_detected": False,
        "sample_texts": [],
        "confidence": 0.0,
    }

    frames = extract_keyframes(video_path, interval=3.0)
    if not frames:
        return result

    if _tesseract_available():
        return _ocr_subtitle_analysis(frames, result)
    else:
        return _heuristic_subtitle_analysis(frames, result)


def _ocr_subtitle_analysis(frames: list, result: dict) -> dict:
    """Use Tesseract OCR to detect subtitle regions and styles."""
    import pytesseract
    from PIL import Image
    import numpy as np

    # Configure Tesseract paths
    tesseract_exe = _find_tesseract_exe()
    if tesseract_exe:
        pytesseract.pytesseract.tesseract_cmd = tesseract_exe
    tessdata_dir = _get_tessdata_dir()

    text_regions = []  # list of (x, y, w, h, text, frame_height)

    for f in frames:
        try:
            img = Image.open(f["path"])
            fh = f.get("height", 1920)
            kwargs = {"output_type": pytesseract.Output.DICT, "lang": "chi_sim+eng"}
            if tessdata_dir:
                kwargs["config"] = f"--tessdata-dir {tessdata_dir}"
            data = pytesseract.image_to_data(img, **kwargs)
            for i, text in enumerate(data["text"]):
                if text.strip() and int(data["conf"][i]) > 30:
                    x, y, w, h = int(data["left"][i]), int(data["top"][i]), int(data["width"][i]), int(data["height"][i])
                    text_regions.append((x, y, w, h, text.strip(), fh))
        except Exception:
            continue

    if not text_regions:
        return _heuristic_subtitle_analysis(frames, result)

    # Analyze position: where do most text blocks appear vertically?
    from collections import Counter
    positions = []
    for x, y, w, h, text, fh in text_regions:
        rel_y = y / fh
        if rel_y < 0.2:
            positions.append("top")
        elif rel_y > 0.7:
            positions.append("bottom")
        else:
            positions.append("center")
    if positions:
        pos_counts = Counter(positions)
        dominant = pos_counts.most_common(1)[0][0]
        if dominant == "bottom":
            result["position"] = "bottom-center"
        elif dominant == "top":
            result["position"] = "top-center"
        else:
            result["position"] = "center"

    # Estimate font size from median text block height
    heights = [h for _, _, _, h, _, _ in text_regions]
    if heights:
        import statistics
        median_h = statistics.median(heights)
        # In 1080p, subtitle font is typically ~48px → height ~60px
        # Scale proportionally
        result["font_size_estimate"] = round(median_h * 0.8)

    # Sample color from text regions
    colors = _sample_text_colors(frames, text_regions)
    if colors:
        result["primary_color"] = colors.get("primary", "#FFFFFF")
        if colors.get("outline"):
            result["outline_color"] = colors["outline"]
            result["outline_detected"] = True

    # Collect sample texts
    result["sample_texts"] = [t for _, _, _, _, t, _ in text_regions[:20]]
    result["detected"] = True
    result["method"] = "ocr"
    result["confidence"] = 0.7

    return result


def _heuristic_subtitle_analysis(frames: list, result: dict) -> dict:
    """Fallback: sample bottom portion of frames to guess subtitle presence and color."""
    from PIL import Image
    import numpy as np

    # Sample the bottom 15% strip across all frames
    bright_text_present = 0
    bottom_colors = []

    for f in frames[:10]:  # sample first 10 frames
        try:
            img = Image.open(f["path"]).convert("RGB")
            arr = np.array(img)
            h, w = arr.shape[:2]
            # Bottom 15% → typical douyin subtitle area
            bottom_strip = arr[int(h * 0.85):, :, :]

            # Check for bright pixels (potential white/yellow text on darker bg)
            gray = np.mean(bottom_strip, axis=2)
            bright_mask = gray > 200
            bright_ratio = bright_mask.sum() / bright_mask.size

            if 0.01 < bright_ratio < 0.3:  # text-like density
                bright_text_present += 1
                # Collect the bright pixel colors
                bright_pixels = bottom_strip[bright_mask]
                if len(bright_pixels) > 0:
                    avg_color = np.mean(bright_pixels, axis=0)
                    bottom_colors.append(tuple(avg_color.astype(int)))
        except Exception:
            continue

    if bright_text_present >= len(frames[:10]) * 0.4:  # 40%+ frames have text-like patterns
        result["detected"] = True
        result["confidence"] = 0.4
        if bottom_colors:
            avg = np.mean(bottom_colors, axis=0).astype(int)
            result["primary_color"] = f"#{avg[0]:02X}{avg[1]:02X}{avg[2]:02X}"

    return result


def _sample_text_colors(frames: list, text_regions: list) -> dict:
    """Sample pixel colors from detected text bounding boxes across frames."""
    from PIL import Image
    import numpy as np

    # Build a mapping from frame path to regions
    frame_map = {}
    for f in frames:
        frame_map[f["path"]] = f

    # We need to map text_regions back to frames. Since text_regions don't carry frame info,
    # we'll sample from the first few frames that have text.
    primary_samples = []
    outline_samples = []

    for f in frames[:5]:
        try:
            img = Image.open(f["path"]).convert("RGB")
            arr = np.array(img)
            h = arr.shape[0]

            # Look at bottom-center area
            bottom = arr[int(h * 0.85):, :, :]
            gray = np.mean(bottom, axis=2)

            # Brightest pixels = text body
            text_mask = gray > 220
            if text_mask.sum() > 50:
                primary_samples.append(np.mean(bottom[text_mask], axis=0))

            # Slightly darker border pixels = outline
            outline_mask = (gray > 30) & (gray < 80)
            if outline_mask.sum() > 20:
                outline_samples.append(np.mean(bottom[outline_mask], axis=0))
        except Exception:
            continue

    result = {}
    if primary_samples:
        avg = np.mean(primary_samples, axis=0).astype(int)
        result["primary"] = f"#{avg[0]:02X}{avg[1]:02X}{avg[2]:02X}"
    if outline_samples:
        avg = np.mean(outline_samples, axis=0).astype(int)
        result["outline"] = f"#{avg[0]:02X}{avg[1]:02X}{avg[2]:02X}"

    return result
