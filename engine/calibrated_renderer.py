"""
像素级标定渲染器 — 基于 font_hei.ttf 实测 fontSize→visible_height 对照表

每层渲染严格使用三参数:
  - x, y: 字形左上角像素坐标 (与参考坐标报告定义一致)
  - visible_height_px: 参考样片实测可见字高
  - 从标定表查表得到精确 fontSize, 不依赖缩放系数

报告: output/_calibration/calibration_report.txt
"""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
FONT_FILE = str(Path(__file__).resolve().parent / "font_hei.ttf")

# ---- 标定表: fontSize → 单字可见高度(px) ----
# 实测方法: textbbox((0,0), '超', font) → bottom-top
_CALIBRATION = {}
_draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
for _sz in range(18, 160):
    _font = ImageFont.truetype(FONT_FILE, size=_sz)
    _box = _draw.textbbox((0, 0), "超", font=_font)
    _h = _box[3] - _box[1]
    _CALIBRATION[_sz] = _h


def _rgba(color: str, alpha: int = 255):
    import re
    color = str(color).strip()
    m = re.match(r"rgba?\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+))?\s*\)", color)
    if m:
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        a = float(m.group(4)) if m.group(4) else 1.0
        return (r, g, b, int(a * 255))
    color = color.lstrip("#")
    if len(color) == 3:
        color = "".join(ch * 2 for ch in color)
    return (int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16), alpha)


def font_for_visible_height(target_h: int) -> ImageFont.FreeTypeFont:
    """查标定表: 找到产生 target_h 可见字高的最小 fontSize"""
    best_sz = 18
    for sz in sorted(_CALIBRATION):
        if _CALIBRATION[sz] >= target_h:
            best_sz = sz
            break
    # 微调: 检查best_sz-1是否更接近
    if best_sz > 18:
        prev_h = _CALIBRATION.get(best_sz - 1, 0)
        curr_h = _CALIBRATION[best_sz]
        if abs(prev_h - target_h) < abs(curr_h - target_h):
            best_sz -= 1
    return ImageFont.truetype(FONT_FILE, size=best_sz)


def baseline_offset(font: ImageFont.FreeTypeFont) -> int:
    """从基线到字形顶部的偏移量 (textbbox top 的绝对值)"""
    box = _draw.textbbox((0, 0), "超", font=font)
    return -box[1]


def render_calibrated_layer(
    layer: Image.Image,
    text: str,
    *,
    x: int,
    y: int,
    visible_height_px: int,
    fill: str,
    stroke_color: str = "#111111",
    stroke_px: int = 5,
    align: str = "center",
    max_width: int = 900,
    background: str | None = None,
    background_shape: str = "rectangle",
    outer_stroke: str | None = None,
    heavy: bool = True,
):
    """渲染一个标定文字层。

    参数语义与参考坐标报告完全一致:
      - x, y: 字形在1080x1920画布上的左上角像素坐标
      - visible_height_px: 参考"可见字高"列的像素值(取中位数)
    """
    draw = ImageDraw.Draw(layer)
    font = font_for_visible_height(visible_height_px)
    box = draw.textbbox((0, 0), text, font=font)
    text_w = box[2] - box[0]
    text_h = box[3] - box[1]
    ascent = baseline_offset(font)

    # 文本水平位置
    if align == "center":
        tx = x + (max_width - text_w) // 2
    else:
        tx = x
    tx = max(4, min(tx, W - text_w - 10))

    # 文本垂直位置: y是字形顶部, PIL需要基线位置
    ty = y + ascent  # 基线 = 顶部 + ascent

    # 背景
    if background:
        pad_x, pad_y = 22, max(8, int(text_h * 0.14))
        bg_x = tx - pad_x if align == "center" else x - pad_x
        bg_x = max(4, bg_x)
        bg_w = text_w + pad_x * 2
        bg_h = text_h + pad_y * 2
        bg_y = y - pad_y
        bg_color = _rgba(background)
        if background_shape == "rounded_bar":
            draw.rounded_rectangle(
                (bg_x, bg_y, bg_x + bg_w, bg_y + bg_h),
                radius=round(bg_h * 0.24),
                fill=bg_color,
            )
        else:
            draw.rectangle((bg_x, bg_y, bg_x + bg_w, bg_y + bg_h), fill=bg_color)

    # 外描边
    if outer_stroke:
        outer_color = _rgba(outer_stroke)
        for ox, oy in [(0, 0), (1, 0), (0, 1)]:
            draw.text(
                (tx + ox, ty + oy), text, font=font,
                fill=outer_color, stroke_width=stroke_px + 3,
                stroke_fill=outer_color,
            )

    # 文字主体(重字: 三层偏移叠加)
    fill_color = _rgba(fill)
    stroke_color_rgba = _rgba(stroke_color)
    offsets = [(0, 0), (1, 0), (0, 1)] if heavy else [(0, 0)]
    for ox, oy in offsets:
        draw.text(
            (tx + ox, ty + oy), text, font=font,
            fill=fill_color,
            stroke_width=stroke_px,
            stroke_fill=stroke_color_rgba,
        )

    # 返回该层的实际占位边界(用于防压字)
    return y, y + text_h + (bg_h - text_h if background else 0)


def render_template_overlay(spec: dict, out_path: str | Path) -> str:
    """按visual_system_catalog_v3模板定义渲染完整叠层"""
    template = spec["template"]
    layers = template["layers"]
    layer_texts = spec.get("_layer_texts", {})
    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    rendered_bottom = 0

    for slot_id in layers:
        text = layer_texts.get(slot_id, "")
        if not text:
            continue
        slot = layers[slot_id]
        x = int(slot["x"])
        y = int(slot["y"])
        # 可见字高取参考中位数
        size_val = int(slot["size"])
        visible_h = size_val

        # 防压字
        if y < rendered_bottom + 6:
            y = rendered_bottom + 6

        _, bottom = render_calibrated_layer(
            image, text,
            x=x, y=y,
            visible_height_px=visible_h,
            fill=str(slot["fill"]),
            stroke_color=str(slot.get("stroke", "#111111")),
            stroke_px=int(slot.get("stroke_px", 5)),
            align=str(slot.get("align", "center")),
            max_width=int(slot["w"]),
            background=str(slot["background"]) if slot.get("background") else None,
            background_shape=str(slot.get("background_shape", "rectangle")),
            outer_stroke=str(slot["outer_stroke"]) if slot.get("outer_stroke") else None,
            heavy=True,
        )
        rendered_bottom = max(rendered_bottom, bottom)

    # CTA箭头
    cta_text = layer_texts.get("cta", "")
    if cta_text and spec.get("cta_arrow_visible"):
        from render_layout import _paste_reference_conversion_asset
        cta_slot = layers["cta"]
        cta_size = int(cta_slot["size"])
        cta_font = font_for_visible_height(cta_size)
        cta_box = ImageDraw.Draw(image).textbbox((0, 0), cta_text, font=cta_font)
        cta_w = cta_box[2] - cta_box[0]
        cta_h = cta_box[3] - cta_box[1]
        cta_tx = int(cta_slot["x"]) + int(cta_slot["w"]) - cta_w
        arrow_sz = max(24, cta_h)
        arrow_x = cta_tx + cta_w + 2
        arrow_y = rendered_bottom - cta_h + (cta_h - arrow_sz) // 2
        _paste_reference_conversion_asset(image, kind="arrow", xy=(arrow_x, arrow_y), size=(arrow_sz, arrow_sz))

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(out_path)
    return str(out_path)
