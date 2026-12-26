"""Regression checks for clip_grader (素材单片调色 + 多帧预览)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from clip_grader import (
    ClipGraderError,
    apply_clip_grade,
    build_clip_grade_sheet,
    extract_clip_frames,
    grade_pool,
    recommend_grade_profile,
)


RULES = {
    "base": {"brightness": 8, "contrast": 5, "saturation": 6, "vibrance": 8,
             "highlights": -15, "shadows": 18, "temperature": [-6, -3], "tint": 0},
    "outdoor": {"brightness": 0, "highlights": -20},
}


class ClipGraderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="clip_grader_")
        self.dir = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _clip(self, name: str, *, color: str = "0x4060C0", duration: float = 8.0) -> Path:
        from test_material_intake import make_clip

        return make_clip(self.dir, name, duration=duration, color=color)

    def test_extract_clip_frames_avoid_edges(self) -> None:
        clip = self._clip("frames.mp4", duration=8.0)
        frames = extract_clip_frames(clip, self.dir / "out", frame_count=4)
        self.assertEqual(len(frames), 4)
        for at, path in frames:
            self.assertGreaterEqual(at, 0.5)
            self.assertLessEqual(at, 7.5)
            self.assertTrue(path.is_file())

    def test_extract_short_clip_raises(self) -> None:
        clip = self._clip("short.mp4", duration=0.8)
        with self.assertRaises(ClipGraderError):
            extract_clip_frames(clip, self.dir / "out", frame_count=3)

    def test_recommend_profiles(self) -> None:
        from PIL import Image

        def fake_frames(luminance: int, count: int = 3) -> list[Path]:
            paths = []
            for index in range(count):
                image = Image.new("L", (100, 100), luminance)
                path = self.dir / f"lum_{index}.png"
                image.save(path)
                paths.append(path)
            return paths

        dark = recommend_grade_profile(fake_frames(40), RULES["base"])
        self.assertEqual(dark.profile_id, "dark")
        self.assertGreater(dark.adjusted_rules.get("brightness", 0), 8)
        normal = recommend_grade_profile(fake_frames(130), RULES["base"])
        self.assertEqual(normal.profile_id, "base")
        bright = recommend_grade_profile(fake_frames(220), RULES["base"])
        self.assertEqual(bright.profile_id, "bright")
        self.assertLess(bright.adjusted_rules.get("highlights", 0), 0)

    def test_build_clip_grade_sheet(self) -> None:
        clip = self._clip("sheet.mp4", duration=6.0)
        result = build_clip_grade_sheet(clip, self.dir / "sheet", RULES, frame_count=3)
        self.assertEqual(result.frame_count, 3)
        self.assertTrue(result.sheet.is_file())
        self.assertGreater(result.sheet.stat().st_size, 1000)
        self.assertIsNotNone(result.recommendation)
        self.assertEqual(len(result.frame_times), 3)

    def test_apply_clip_grade_produces_graded(self) -> None:
        clip = self._clip("apply.mp4", duration=4.0)
        out = self.dir / "apply_graded.mp4"
        result = apply_clip_grade(clip, out, RULES)
        self.assertTrue(result.is_file())
        from material_intake import probe_media

        probe = probe_media(out)
        self.assertTrue(probe.has_video)
        self.assertTrue(probe.has_audio)

    def test_grade_pool_batch(self) -> None:
        pool = self.dir / "pool"
        pool.mkdir()
        self._clip_to(pool, "a", color="0x4060C0")
        self._clip_to(pool, "b", color="0x40A060")
        report = grade_pool(pool, rules=RULES, frame_count=3)
        self.assertEqual(report["graded_count"], 2)
        self.assertEqual(report["pending_count"], 0)
        graded_dir = Path(report["graded_dir"])
        self.assertTrue((graded_dir / "a_graded.mp4").is_file())
        # 幂等：再跑一次 → already_graded
        report2 = grade_pool(pool, rules=RULES, frame_count=3)
        self.assertEqual(report2["already_graded"], 2)
        self.assertEqual(report2["graded_count"], 0)

    def _clip_to(self, pool: Path, name: str, color: str) -> None:
        from test_material_intake import make_clip

        make_clip(pool, f"{name}.mp4", duration=6.0, color=color)

    def test_cli_main_json(self) -> None:
        import io
        import clip_grader

        clip = self._clip("cli.mp4", duration=5.0)
        captured = io.StringIO()
        with unittest.mock.patch("sys.stdout", captured):
            code = clip_grader.main(["--clip", str(clip), "--rules", _write_rules(self.dir), "--frames", "3", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(captured.getvalue())
        self.assertEqual(payload["frame_count"], 3)
        self.assertIn("sheet", payload)


def _write_rules(directory: Path) -> str:
    path = directory / "rules.json"
    path.write_text(json.dumps(RULES, ensure_ascii=False), encoding="utf-8")
    return str(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
