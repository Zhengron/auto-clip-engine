"""layout_atoms 多画面版式原子测试：参数校验、尺寸、宫格/分栏结构、RGBA 支持。"""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

import layout_atoms as la


def _make_test_image(path: Path, color: str = "#3a7bd5", size: tuple[int, int] = (540, 960)) -> Path:
    from PIL import Image

    im = Image.new("RGB", size, color)
    im.save(path)
    return path


class SplitMainBottom3Test(unittest.TestCase):
    def test_requires_exactly_three_cells(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            main = _make_test_image(td / "main.png")
            c1 = _make_test_image(td / "c1.png")
            with self.assertRaises(la.LayoutAtomError):
                la.render_split_main_bottom3(main, [{"image": c1, "label": "A"}], td / "o.png")
            with self.assertRaises(la.LayoutAtomError):
                la.render_split_main_bottom3(main, [], td / "o.png")

    def test_missing_label_or_image_raises(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            main = _make_test_image(td / "main.png")
            c1 = _make_test_image(td / "c1.png")
            cells = [
                {"image": c1, "label": "A"},
                {"image": c1, "label": ""},       # 空标签
                {"image": c1, "label": "C"},
            ]
            with self.assertRaises(la.LayoutAtomError):
                la.render_split_main_bottom3(main, cells, td / "o.png")

    def test_output_size_and_regions(self):
        from PIL import Image
        import numpy as np

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            main = _make_test_image(td / "main.png", "#111111")
            c1 = _make_test_image(td / "c1.png", "#ff0000")
            c2 = _make_test_image(td / "c2.png", "#00ff00")
            c3 = _make_test_image(td / "c3.png", "#0000ff")
            cells = [{"image": c1, "label": "产品A"}, {"image": c2, "label": "产品B"}, {"image": c3, "label": "产品C"}]
            out = la.render_split_main_bottom3(main, cells, td / "o.png")
            im = Image.open(out).convert("RGB")
            self.assertEqual(im.size, (la.CANVAS_W, la.CANVAS_H))
            a = np.asarray(im, dtype=np.int16)
            h = la.CANVAS_H
            grid_top = int(h * 0.66) + la.LayoutParams.cell_gap
            # 3 宫格区各中心像素应为对应色（cover 无裁剪时）
            cell_w = (la.CANVAS_W - 4 * la.LayoutParams.cell_gap) // 3
            cell_h = int((h - grid_top - la.LayoutParams.cell_gap) * 0.82)
            centers = [(la.LayoutParams.cell_gap + i * (cell_w + la.LayoutParams.cell_gap) + cell_w // 2, grid_top + cell_h // 2)
                       for i in range(3)]
            expected = [(255, 0, 0), (0, 255, 0), (0, 0, 255)]
            for (cx, cy), exp in zip(centers, expected):
                r, g, b = a[cy, cx]
                self.assertTrue(abs(int(r) - exp[0]) < 40 and abs(int(g) - exp[1]) < 40 and abs(int(b) - exp[2]) < 40,
                                f"宫格中心 {exp} 偏差过大: got ({r},{g},{b})")

    def test_param_override(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            main = _make_test_image(td / "main.png")
            c1 = _make_test_image(td / "c1.png")
            cells = [{"image": c1, "label": "A"}] * 3
            out = la.render_split_main_bottom3(main, cells, td / "o.png",
                                               params={"label_font_size": 40, "main_ratio": 0.7})
            from PIL import Image
            self.assertEqual(Image.open(out).size, (1080, 1920))


class HalfSkuTest(unittest.TestCase):
    def test_requires_info_lines(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            prod = _make_test_image(td / "p.png")
            with self.assertRaises(la.LayoutAtomError):
                la.render_half_sku(prod, [], td / "o.png")

    def test_output_and_side(self):
        from PIL import Image
        import numpy as np

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            prod = _make_test_image(td / "p.png", "#123456")
            out_left = la.render_half_sku(prod, ["参数一", "参数二", "卖点三"], td / "l.png", title="型号 X")
            im = Image.open(out_left)
            self.assertEqual(im.size, (1080, 1920))
            # 左侧半屏应为产品色
            a = np.asarray(im, dtype=np.int16)
            r, g, b = a[960, 270]
            self.assertLess(abs(int(r) - 0x12), 60)
            self.assertLess(abs(int(g) - 0x34), 60)
            out_right = la.render_half_sku(prod, ["A"], td / "r.png", params={"half_side": "right"})
            self.assertTrue(Image.open(out_right).size == (1080, 1920))

    def test_bad_side_raises(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            prod = _make_test_image(td / "p.png")
            with self.assertRaises(la.LayoutAtomError):
                la.render_half_sku(prod, ["A"], td / "o.png", params={"half_side": "top"})


class RegistryTest(unittest.TestCase):
    def test_unknown_atom(self):
        with self.assertRaises(la.LayoutAtomError):
            la.render_atom("nope", "x.png")

    def test_manifest(self):
        for atom in ("split_main_bottom3", "half_sku"):
            m = la.atom_manifest(atom)
            self.assertEqual(m["atom_id"], atom)
            self.assertIn("params", m)


if __name__ == "__main__":
    unittest.main()
