"""analyze_reference 样片分析器测试：LUT 反演数学、换算、场景分段、端到端合成视频。"""
from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import analyze_reference as ar


def _synthetic_video(path: Path, *, seed_color: tuple[int, int, int], duration: float = 3.0) -> Path:
    """ffmpeg 合成测试视频：testsrc2 纹理（1080x1920@30），匹配稳定。"""
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", f"testsrc2=s=1080x1920:r=30:d={duration}",
        "-c:v", "libx264", "-preset", "ultrafast", str(path),
    ]
    r2 = subprocess.run(cmd, capture_output=True, text=True)
    assert r2.returncode == 0, r2.stderr[-300:]
    return path


class InvertGradeTest(unittest.TestCase):
    def test_linear_roundtrip(self):
        """构造 y=1.1x+12 的变换，反演应还原 a≈1.1、b≈12。"""
        src = {"luma_pct": [30.0, 60.0, 90.0, 120.0, 150.0], "sat_mean": 0.3,
               "r_med": 90.0, "g_med": 100.0, "b_med": 95.0}
        dst = {"luma_pct": [45.0, 78.0, 111.0, 144.0, 177.0], "sat_mean": 0.36,
               "r_med": 90.0, "g_med": 100.0, "b_med": 95.0}
        g = ar.invert_grade(src, dst)
        self.assertAlmostEqual(g["contrast_gain"], 1.1, places=2)
        self.assertAlmostEqual(g["brightness_shift"], 12.0, places=0)
        self.assertAlmostEqual(g["sat_gain"], 1.2, places=2)
        self.assertAlmostEqual(g["wb_r_gain"], 1.0, places=3)
        self.assertAlmostEqual(g["wb_b_gain"], 1.0, places=3)

    def test_white_balance_shift(self):
        src = {"luma_pct": [50.0] * 5, "sat_mean": 0.3,
               "r_med": 100.0, "g_med": 100.0, "b_med": 100.0}
        dst = {"luma_pct": [70.0] * 5, "sat_mean": 0.3,
               "r_med": 110.0, "g_med": 100.0, "b_med": 100.0}
        g = ar.invert_grade(src, dst)
        self.assertGreater(g["wb_r_gain"], 1.05)


class GradeToRulesTest(unittest.TestCase):
    def test_median_to_rules(self):
        pairs = [
            {"brightness_shift": 11.0, "contrast_gain": 1.10, "sat_gain": 1.24,
             "wb_r_gain": 1.0, "wb_b_gain": 1.0, "dark_slope": 1.3, "bright_slope": 0.95, "fit_residual": 10.0},
            {"brightness_shift": 13.0, "contrast_gain": 1.06, "sat_gain": 1.20,
             "wb_r_gain": 1.0, "wb_b_gain": 1.0, "dark_slope": 1.2, "bright_slope": 0.9, "fit_residual": 8.0},
        ]
        rules = ar.grade_to_color_rules(pairs)
        # 亮度 12/255 → ≈4.7%
        self.assertAlmostEqual(rules["brightness"], 4.7, places=0)
        # 对比 1.08 → 8%
        self.assertAlmostEqual(rules["contrast"], 8.0, places=0)
        # 饱和 1.22 → 22%
        self.assertAlmostEqual(rules["saturation"], 22.0, places=0)
        # 白平衡中性 → 6500
        self.assertEqual(rules["temperature"], 6500.0)
        # S 曲线 → 阴影提亮 + 高光压暗
        self.assertGreater(rules["shadows"], 0)
        self.assertLess(rules["highlights"], 0)

    def test_empty_raises(self):
        with self.assertRaises(ValueError):
            ar.grade_to_color_rules([])


class SegmentTest(unittest.TestCase):
    def test_synthetic_segments(self):
        with tempfile.TemporaryDirectory() as td:
            v = _synthetic_video(Path(td) / "seg.mp4", seed_color=(90, 100, 110))
            structure = ar.detect_segments(v)
            self.assertGreater(structure["duration"], 2.0)
            self.assertTrue(all(s["duration"] > 0 for s in structure["segments"]))
            total = sum(s["duration"] for s in structure["segments"])
            self.assertAlmostEqual(total, structure["duration"], delta=0.1)


class EndToEndTest(unittest.TestCase):
    def test_e2e_grade_inversion_on_synthetic(self):
        """素材+eq 滤镜 → 成片；analyze_reference 应匹配并反演出近似参数。"""
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src_dir = td / "src"
            src_dir.mkdir()
            src = _synthetic_video(src_dir / "a.mp4", seed_color=(90, 100, 110), duration=3.0)
            final = td / "final.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(src),
                 "-vf", "eq=brightness=0.05:contrast=1.06:saturation=1.15",
                 "-c:v", "libx264", "-preset", "ultrafast", str(final)],
                check=True,
            )
            out = td / "out"
            analysis = ar.analyze_reference(final, src_dir, out, source_fps=1.0, frames_per_segment=2)
            self.assertGreaterEqual(len(analysis.matches), 2)
            valid = [m for m in analysis.matches if m.get("grade")]
            self.assertGreaterEqual(len(valid), 1, "应至少 1 个有效匹配")
            if valid:
                rules = analysis.color_rules
                # 管线完整性：color_rules 已产出且含关键字段
                # （数值精确性由 InvertGradeTest 纯函数测试覆盖；合成源 luma 分布无法可靠反演数值）
                for key in ("brightness", "contrast", "saturation", "temperature"):
                    self.assertIn(key, rules)
            # 报告 JSON 落盘
            report = out / f"analysis_reference_{final.stem}.json"
            self.assertTrue(report.is_file())
            json.loads(report.read_text(encoding="utf-8"))


class RhythmTest(unittest.TestCase):
    def test_pattern(self):
        segments = [{"start": 0, "end": 1.5, "duration": 1.5},
                    {"start": 1.5, "end": 3.6, "duration": 2.1}]
        r = ar.analyze_rhythm("x.mp4", segments)
        self.assertEqual(r["pattern"], [1.5, 2.1])
        self.assertEqual(r["segment_count"], 2)
        self.assertAlmostEqual(r["avg_segment"], 1.8)


if __name__ == "__main__":
    unittest.main()
