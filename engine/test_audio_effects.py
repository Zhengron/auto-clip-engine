"""Regression checks for audio_effects (音效/卡点)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from audio_effects import (
    SFX_WHITELIST,
    audio_layer_budget_check,
    build_beat_grid,
    align_cut_times,
    build_sfx_mix,
    transition_sfx_plan,
)


class BeatGridTests(unittest.TestCase):
    def test_grid_from_bpm(self) -> None:
        grid = build_beat_grid(120.0, 12.0)
        self.assertAlmostEqual(grid.beat_seconds, 0.5)
        self.assertEqual(grid.total_beats, 24)

    def test_no_bpm_returns_neutral_grid(self) -> None:
        grid = build_beat_grid(None, 12.0)
        self.assertEqual(grid.bpm, 0.0)
        self.assertEqual(grid.total_beats, 0)

    def test_nearest_beat_within_tolerance(self) -> None:
        grid = build_beat_grid(120.0, 12.0)  # 每拍 0.5s
        self.assertEqual(grid.nearest_beat(3.05), 3.0)
        self.assertEqual(grid.nearest_beat(2.9), 3.0)

    def test_nearest_beat_beyond_tolerance_keeps_original(self) -> None:
        grid = build_beat_grid(120.0, 12.0)
        self.assertEqual(grid.nearest_beat(3.4), 3.5)   # 距 3.5 为 0.1 ≤ 容差 → 吸到 3.5
        grid_1s = build_beat_grid(60.0, 12.0)           # 每拍 1.0s
        self.assertEqual(grid_1s.nearest_beat(3.4), 3.4)  # 距 3.0 为 0.4 > 0.25 → 保持原值
        self.assertEqual(grid_1s.nearest_beat(3.2), 3.0)  # 距 3.0 为 0.2 ≤ 0.25 → 吸到 3.0

    def test_align_cut_times(self) -> None:
        grid = build_beat_grid(120.0, 12.0)
        cuts = align_cut_times([0.0, 3.05, 6.2, 9.4], grid)
        self.assertEqual(cuts, [0.0, 3.0, 6.0, 9.5])  # 9.4 距 9.5 为 0.1 → 吸到 9.5

    def test_align_cut_times_fixed(self) -> None:
        grid = build_beat_grid(120.0, 12.0)
        cuts = align_cut_times([0.0, 3.05, 6.2, 9.45], grid)
        self.assertEqual(cuts, [0.0, 3.0, 6.0, 9.5])


class SfxPlanTests(unittest.TestCase):
    def test_transition_sfx_plan(self) -> None:
        plan = transition_sfx_plan([3.0, 6.0, 9.0])
        self.assertEqual(len(plan), 3)
        self.assertEqual(plan[0]["at_seconds"], 3.0)
        self.assertEqual(plan[0]["sfx"], "whoosh_soft")
        self.assertEqual(plan[0]["volume_db"], -20.0)

    def test_sfx_not_in_whitelist_rejected(self) -> None:
        with self.assertRaises(ValueError):
            transition_sfx_plan([3.0], sfx_name="explosion")

    def test_audio_layer_budget(self) -> None:
        self.assertEqual(audio_layer_budget_check(["voiceover", "bgm", "sfx"]), [])
        violations = audio_layer_budget_check(["voiceover", "bgm", "sfx", "sfx2"])
        self.assertTrue(any("超过上限" in v for v in violations))
        self.assertTrue(any("人声层多于 1 层" in v for v in audio_layer_budget_check(["voiceover", "voiceover"])))


class SfxMixTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="sfx_mix_")
        self.dir = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_build_sfx_mix_produces_audio(self) -> None:
        plan = transition_sfx_plan([0.5, 3.0])
        out = self.dir / "sfx_mix.wav"
        result = build_sfx_mix(plan, out, total_duration=6.0)
        self.assertTrue(result.is_file())
        self.assertGreater(result.stat().st_size, 1000)
        from material_intake import probe_media

        probe = probe_media(out)
        self.assertTrue(probe.has_audio)


class SfxEdgeTests(unittest.TestCase):
    """覆盖 audio_effects 的合成兜底与 sfx_dir 分支（目标 ≥90%）。"""
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="sfx_edge_")
        self.dir = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_synthesize_sfx_variants(self) -> None:
        from audio_effects import _synthesize_sfx

        for name in ("whoosh", "impact", "click"):
            out = self.dir / f"{name}.wav"
            _synthesize_sfx(name, out)
            self.assertTrue(out.is_file())
            self.assertGreater(out.stat().st_size, 500)

    def test_sfx_dir_override(self) -> None:
        from audio_effects import build_sfx_mix, transition_sfx_plan

        sfx_dir = self.dir / "sfx"
        sfx_dir.mkdir()
        import subprocess

        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.2:sample_rate=24000",
             str(sfx_dir / "whoosh_soft.wav")],
            check=True, capture_output=True,
        )
        plan = transition_sfx_plan([1.0])
        out = self.dir / "mix.wav"
        build_sfx_mix(plan, out, total_duration=3.0, sfx_dir=sfx_dir)
        self.assertTrue(out.is_file())

    def test_sfx_mix_empty_events_fails(self) -> None:
        from audio_effects import build_sfx_mix

        with self.assertRaises(ValueError):
            build_sfx_mix([], self.dir / "empty.wav", total_duration=3.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
