"""layout_atoms.py — 多画面版式原子（P-B 首批，备忘 §2.3 / 样片分析 §2.3）。

从样片提取的版式特征（2026-08-05 对标分析）：
  - split_main_bottom3：主画面（上 2/3）+ 底部 3 宫格（各含产品图 + 名称标签）；
    样片竖分割线 ≈0.42/0.67，标签卡重复出现在 y≈306/550/590（归一化）。
  - half_sku：半屏产品图 + 信息区（左右分栏，分栏线 ≈0.28-0.35）。

设计原则：
  - 通用：所有参数走 params 字典（客户档案可覆盖），零客户硬编码（D1/D4）。
  - 输出完整画面 PNG（1080x1920@30 画布），供 production 作为版式段画面或叠层。
  - 结构校验：宫格数量/标签/图片缺失均显式报错，不静默降级（与 asset_catalog 同纪律）。
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

CANVAS_W, CANVAS_H = 1080, 1920
DEFAULT_FONT = "font_hei.ttf"
FONT_DIR = Path(__file__).resolve().parent


class LayoutAtomError(ValueError):
    pass


@dataclass(frozen=True)
class LayoutParams:
    """版式原子参数（客户档案 layout 可覆盖）。"""
    canvas_w: int = CANVAS_W
    canvas_h: int = CANVAS_H
    font: str = DEFAULT_FONT
    label_font_size: int = 34
    title_font_size: int = 56
    info_font_size: int = 44
    label_fill: str = "#ffffff"
    label_stroke: str = "#111111"
    label_stroke_width: int = 4
    label_bg: str = "rgba(0,0,0,140)"
    cell_gap: int = 10
    main_ratio: float = 0.66       # 主画面占高比例（split_main_bottom3）
    half_split: float = 0.5        # 分栏线位置（half_sku，相对宽）
    half_side: str = "left"        # 产品图在左/右（half_sku）

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any] | None) -> "LayoutParams":
        if not mapping:
            return cls()
        known = {f: mapping.get(f, getattr(cls(), f)) for f in cls.__dataclass_fields__}
        return cls(**known)


def _font(size: int, name: str | None = None):
    from PIL import ImageFont

    family = name or DEFAULT_FONT
    return ImageFont.truetype(str(FONT_DIR / family), size)


def _hex_to_rgba(color: str, alpha: int | None = None) -> tuple[int, int, int, int]:
    """支持 #rrggbb 与 rgba(r,g,b,a)。"""
    if color.startswith("rgba"):
        inner = color[5:-1]
        r, g, b, a = (int(x.strip()) for x in inner.split(","))
        return (r, g, b, a)
    if color.startswith("#"):
        r = int(color[1:3], 16)
        g = int(color[3:5], 16)
        b = int(color[5:7], 16)
        return (r, g, b, alpha if alpha is not None else 255)
    raise LayoutAtomError(f"不支持的颜色格式: {color!r}")


def _draw_label(draw, cx: int, y: int, text: str, params: LayoutParams) -> None:
    """宫格底部产品名标签：半透明底 + 白字描边（样片标签样式）。"""
    from PIL import ImageDraw

    bg = _hex_to_rgba(params.label_bg)
    font = _font(params.label_font_size, params.font)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0] + 16
    th = bbox[3] - bbox[1] + 10
    draw.rounded_rectangle(
        (cx - tw // 2, y, cx + tw // 2, y + th), radius=10, fill=bg
    )
    draw.text(
        (cx, y + th // 2), text, font=font, fill=params.label_fill,
        anchor="mm", stroke_width=params.label_stroke_width,
        stroke_fill=params.label_stroke,
    )


def _load_scaled_image(path: str | Path, box: tuple[int, int, int, int]) -> "Any":
    """加载图片并按 cover 方式填充到 box (x,y,w,h)。"""
    from PIL import Image

    with Image.open(path) as im:
        im = im.convert("RGB")
        x, y, w, h = box
        tw, th = im.size
        scale = max(w / tw, h / th)
        nw, nh = int(tw * scale), int(th * scale)
        im = im.resize((nw, nh), Image.LANCZOS)
        left = (nw - w) // 2
        top = (nh - h) // 2
        return im.crop((left, top, left + w, top + h))


# ---------------------------------------------------------------- split_main_bottom3

def render_split_main_bottom3(
    main_frame: str | Path,
    cells: Sequence[Mapping[str, Any]],
    out_path: str | Path,
    *,
    params: Mapping[str, Any] | None = None,
) -> Path:
    """主画面 + 底部 3 宫格（各含产品图 + 产品名标签）。

    cells: [{image: 路径, label: 产品名}]，必须 3 个。
    """
    from PIL import Image, ImageDraw

    p = LayoutParams.from_mapping(params)
    if len(cells) != 3:
        raise LayoutAtomError(f"split_main_bottom3 需要 3 个宫格，收到 {len(cells)}")
    for idx, cell in enumerate(cells):
        if not cell.get("image") or not str(cell.get("label", "")).strip():
            raise LayoutAtomError(f"宫格 {idx} 缺 image 或 label")

    canvas = Image.new("RGB", (p.canvas_w, p.canvas_h), (8, 8, 8))
    draw = ImageDraw.Draw(canvas)

    main_h = int(p.canvas_h * p.main_ratio)
    gap = p.cell_gap
    # 主画面：cover 填充上部
    main = _load_scaled_image(main_frame, (0, 0, p.canvas_w, main_h))
    canvas.paste(main, (0, 0))
    # 主画面底部压暗渐变条（提升标签可读性，样片特征）
    shade = Image.new("L", (p.canvas_w, 120), 0)
    from PIL import ImageFilter

    for i in range(120):
        alpha = int(180 * (i / 120))
        draw.rectangle((0, main_h - 120 + i, p.canvas_w, main_h - 120 + i + 1), fill=(0, 0, 0, 0))

    # 底部宫格区
    grid_top = main_h + gap
    grid_h = p.canvas_h - grid_top - gap
    cell_w = (p.canvas_w - 4 * gap) // 3
    cell_h = int(grid_h * 0.82)          # 上部为图
    label_h = grid_h - cell_h - gap      # 下部为标签
    cell_positions = [(gap + i * (cell_w + gap), grid_top) for i in range(3)]

    for i, (cell, (cx, cy)) in enumerate(zip(cells, cell_positions)):
        box = (cx, cy, cell_w, cell_h)
        img = _load_scaled_image(cell["image"], box)
        canvas.paste(img, (cx, cy))
        draw.rectangle((cx, cy, cx + cell_w - 1, cy + cell_h - 1), outline=(255, 255, 255, 120), width=2)
        label_y = cy + cell_h + 4
        _draw_label(draw, cx + cell_w // 2, label_y, str(cell["label"]), p)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return out


# ---------------------------------------------------------------- half_sku

def render_half_sku(
    product_image: str | Path,
    info_lines: Sequence[str],
    out_path: str | Path,
    *,
    params: Mapping[str, Any] | None = None,
    title: str = "",
) -> Path:
    """半屏产品图 + 信息区（左右分栏）。info_lines 逐行展示（样片参数/卖点条带）。"""
    from PIL import Image, ImageDraw

    p = LayoutParams.from_mapping(params)
    if not info_lines:
        raise LayoutAtomError("half_sku 需要至少 1 行信息")
    if p.half_side not in ("left", "right"):
        raise LayoutAtomError(f"half_side 必须为 left/right: {p.half_side!r}")

    canvas = Image.new("RGB", (p.canvas_w, p.canvas_h), (10, 10, 12))
    draw = ImageDraw.Draw(canvas)
    img_w = int(p.canvas_w * p.half_split)
    if p.half_side == "left":
        img_box = (0, 0, img_w, p.canvas_h)
        info_x = img_w + 30
        info_w = p.canvas_w - img_w - 60
    else:
        img_box = (p.canvas_w - img_w, 0, img_w, p.canvas_h)
        info_x = 30
        info_w = p.canvas_w - img_w - 60

    img = _load_scaled_image(product_image, img_box)
    canvas.paste(img, (img_box[0], img_box[1]))
    draw.rectangle((img_box[0], img_box[1], img_box[0] + img_box[2] - 1, img_box[1] + img_box[3] - 1),
                   outline=(255, 255, 255, 100), width=2)

    y = 140
    if title:
        tfont = _font(p.title_font_size, p.font)
        draw.text((info_x, y), title, font=tfont, fill="#ffe600", stroke_width=4, stroke_fill="#111111")
        y += p.title_font_size + 30
    y += 40
    ifont = _font(p.info_font_size, p.font)
    for idx, line in enumerate(info_lines[:6]):
        bg = _hex_to_rgba("rgba(0,0,0,120)")
        bbox = draw.textbbox((0, 0), line, font=ifont)
        tw = min(bbox[2] - bbox[0], info_w) + 24
        th = bbox[3] - bbox[1] + 20
        draw.rounded_rectangle((info_x - 12, y, info_x - 12 + tw, y + th), radius=12, fill=bg)
        fill = "#ffe600" if idx % 2 == 0 else "#ffffff"
        draw.text((info_x, y + th // 2), line, font=ifont, fill=fill, anchor="lm",
                  stroke_width=3, stroke_fill="#111111")
        y += th + 16

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return out


# ---------------------------------------------------------------- 便捷入口

ATOM_REGISTRY: dict[str, Any] = {
    "split_main_bottom3": render_split_main_bottom3,
    "half_sku": render_half_sku,
}


def render_atom(atom_id: str, out_path: str | Path, **kwargs: Any) -> Path:
    """按 atom_id 渲染版式原子（production 分镜 layout 字段入口）。"""
    if atom_id not in ATOM_REGISTRY:
        raise LayoutAtomError(f"未知版式原子: {atom_id}（可用: {sorted(ATOM_REGISTRY)}）")
    return ATOM_REGISTRY[atom_id](out_path=out_path, **kwargs)


def atom_manifest(atom_id: str) -> dict[str, Any]:
    """版式原子清单（供 P-B 版式原子矩阵 / 平台 UI 展示）。"""
    return {
        "atom_id": atom_id,
        "canvas": f"{CANVAS_W}x{CANVAS_H}",
        "params": list(LayoutParams.__dataclass_fields__),
        "spec": ("主画面+底部3宫格(SKU图+产品名标签)" if atom_id == "split_main_bottom3"
                 else "半屏产品图+信息条带" if atom_id == "half_sku" else "未知"),
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="多画面版式原子渲染")
    parser.add_argument("atom", choices=sorted(ATOM_REGISTRY))
    parser.add_argument("--main", help="主画面帧路径（split_main_bottom3）")
    parser.add_argument("--cells", nargs="+", help="宫格: image:label（3 个）")
    parser.add_argument("--product", help="产品图路径（half_sku）")
    parser.add_argument("--info", nargs="+", help="信息行（half_sku）")
    parser.add_argument("--title", default="")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.atom == "split_main_bottom3":
        if not args.main or not args.cells or len(args.cells) != 3:
            raise SystemExit("split_main_bottom3 需要 --main 和 3 个 --cells image:label")
        cells = []
        for c in args.cells:
            img, _, label = c.partition(":")
            cells.append({"image": img, "label": label})
        render_split_main_bottom3(args.main, cells, args.out)
    else:
        if not args.product or not args.info:
            raise SystemExit("half_sku 需要 --product 和 --info")
        render_half_sku(args.product, args.info, args.out, title=args.title)
    print(f"已输出: {args.out}")
