"""Regression checks for color_grade + transition_engine (P1-2 四大能力之调色/转场)."""
from __future__ import annotations

import tempfile
import unittest
import unittest.mock
from pathlib import Path

from color_grade import (
    ColorGradeSpec,
    apply_color_grade,
    grade_contact_sheet,
    grade_spec_from_rules,
    grade_still_frame,
)
from transition_engine import (
    BLACKLIST_TOKENS,
    TransitionPlanError,
    build_transition_plan,
    transition_budget,
    xfade_filter_line,
    BoundaryTransition,
)


class ColorGradeSpecTests(unittest.TestCase):
    def test_rule_compilation_matches_sop(self) -> None:
        rules = {
            "base": {
                "brightness": 8, "contrast": 5, "saturation": 6, "vibrance": 8,
                "highlights": -15, "shadows": 18, "temperature": [-6, -3], "tint": 0,
            },
            "outdoor": {"brightness": 0, "highlights": -20},
        }
        spec = grade_spec_from_rules(rules)
        self.assertEqual(spec.brightness, 8.0)
        self.assertEqual(spec.contrast, 5.0)
        self.assertEqual(spec.saturation, 6.0)
        # 色温区间 [-6,-3]（负=偏冷）→ 6500 - (-4.5)*120 = 7040K（更冷/偏蓝）
        self.assertAlmostEqual(spec.temperature_kelvin, 7040.0)
        filters = spec.to_filter()
        self.assertIn("eq=brightness=0.080:contrast=1.050:saturation=1.060", filters)
        self.assertIn(
            "colorbalance=rs=0.180:gs=0.180:bs=0.180:rh=-0.150:gh=-0.150:bh=-0.150",
            filters,
        )
        self.assertIn("colortemperature=temperature=7040", filters)
        self.assertIn("vibrance=intensity=0.080", filters)

    def test_outdoor_variant_picked_by_background_class(self) -> None:
        rules = {
            "base": {"brightness": 8},
            "outdoor": {"brightness": 0, "highlights": -20},
        }
        indoor = grade_spec_from_rules(rules, background_class="BG-01")
        outdoor = grade_spec_from_rules(rules, background_class="outdoor_factory")
        self.assertEqual(indoor.brightness, 8.0)
        self.assertEqual(outdoor.brightness, 0.0)
        self.assertEqual(outdoor.highlights, -20.0)

    def test_invalid_rule_value_rejected(self) -> None:
        with self.assertRaises(ValueError):
            grade_spec_from_rules({"base": {"brightness": "很亮"}})

    def test_neutral_spec_emits_empty_filter(self) -> None:
        self.assertEqual(ColorGradeSpec().to_filter(), "")


class ColorGradeApplyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="grade_apply_")
        self.dir = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _clip(self, name: str) -> Path:
        from test_material_intake import make_clip

        return make_clip(self.dir, name, duration=2.0)

    def test_apply_color_grade_produces_playable_video(self) -> None:
        clip = self._clip("in.mp4")
        out = self.dir / "out.mp4"
        rules = {"base": {"brightness": 8, "contrast": 5, "saturation": 6, "vibrance": 8,
                          "highlights": -15, "shadows": 18, "temperature": [-6, -3]}}
        result = apply_color_grade(clip, out, rules)
        self.assertTrue(result.is_file())
        from material_intake import probe_media

        probe = probe_media(out)
        self.assertTrue(probe.has_video)

    def test_grade_still_frame(self) -> None:
        clip = self._clip("frame.mp4")
        png = self.dir / "graded.png"
        rules = {"base": {"brightness": 8}}
        result = grade_still_frame(clip, png, rules)
        self.assertTrue(result.is_file())
        self.assertGreater(result.stat().st_size, 1000)


class ReferenceReplicaGradeIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="grade_integration_")
        self.dir = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_background_class_for_intent(self) -> None:
        from reference_replica import _background_class_for_intent

        self.assertEqual(_background_class_for_intent("customer_site_context"), "outdoor")
        self.assertEqual(_background_class_for_intent("on_site_shooting"), "outdoor")
        self.assertEqual(_background_class_for_intent("office_planning"), "base")
        self.assertEqual(_background_class_for_intent("postproduction_workflow"), "base")

    def test_build_base_with_grade_rules(self) -> None:
        from reference_replica import _build_base
        from test_material_intake import make_clip

        clip_a = make_clip(self.dir, "a.mp4", duration=2.0)
        clip_b = make_clip(self.dir, "b.mp4", duration=2.0)
        storyboard = [
            {"scene_id": "S01", "intent": "customer_site_context", "trim_start_seconds": 0.0,
             "duration_seconds": 2.0, "media": str(clip_a), "source_path": str(clip_a)},
            {"scene_id": "S02", "intent": "office_planning", "trim_start_seconds": 0.0,
             "duration_seconds": 2.0, "media": str(clip_b), "source_path": str(clip_b)},
        ]
        rules = {"base": {"brightness": 8, "contrast": 5, "saturation": 6},
                 "outdoor": {"brightness": 0, "highlights": -20}}
        out = self.dir / "graded_base.mp4"
        duration = _build_base(storyboard, out, {"type": "fade", "duration_seconds": 0.3}, grade_rules=rules)
        self.assertGreater(duration, 3.0)
        self.assertTrue(out.is_file())
        from material_intake import probe_media

        probe = probe_media(out)
        self.assertTrue(probe.has_video)


class TransitionEngineTests(unittest.TestCase):
    def test_budget_rules(self) -> None:
        self.assertEqual(transition_budget(4, 12.0), 3)   # 4 镜=3 边界，预算 4 → 3
        self.assertEqual(transition_budget(5, 20.0), 4)   # 5 镜=4 边界，预算 6 → 4
        self.assertEqual(transition_budget(10, 40.0), 9)  # 10 镜=9 边界，>30s 每10s≤3 → 9

    def test_blacklist_rejected(self) -> None:
        with self.assertRaises(TransitionPlanError):
            build_transition_plan(
                [("口播人物", "设备画面")],
                [{"from": "口播人物", "to": "设备画面", "transition": "旋转"}],
                duration_seconds=12.0,
            )

    def test_rule_matched_plan(self) -> None:
        rules = [
            {"rule_id": "TR01", "from": "口播人物", "to": "设备/业务画面", "transition": "fade", "duration": 0.3},
            {"rule_id": "TR02", "from": "厂区外景", "to": "车间内部", "transition": "slideleft_or_fade", "duration": 0.3},
            {"rule_id": "TR04", "from": "连续生产线", "to": "连续生产线", "transition": "cut", "duration": 0.0},
        ]
        plan = build_transition_plan(
            [("口播人物", "设备/业务画面"), ("连续生产线", "连续生产线")],
            rules,
            duration_seconds=12.0,
        )
        self.assertEqual(plan.used, 2)
        self.assertEqual(plan.transitions[0].transition, "fade")
        self.assertEqual(plan.transitions[1].transition, "none")
        self.assertEqual(plan.violations, [])

    def test_white_flash_only_once(self) -> None:
        rules = [{"from": "开篇", "to": "大场景", "transition": "fadewhite", "duration": 0.2}]
        with self.assertRaises(TransitionPlanError):
            build_transition_plan(
                [("开篇", "大场景"), ("开篇", "大场景")],
                rules,
                duration_seconds=20.0,
            )

    def test_budget_violation_raises(self) -> None:
        rules = [{"from": "a", "to": "b", "transition": "fade"}]
        # 12s 预算 4，构造 5 个边界 → 超预算
        with self.assertRaises(TransitionPlanError):
            build_transition_plan(
                [("a", "b")] * 5,
                rules,
                duration_seconds=12.0,
            )

    def test_xfade_filter_line(self) -> None:
        boundary = BoundaryTransition(1, "TR01", "fade", 0.3, "rule")
        line = xfade_filter_line(boundary, "v0", "v1", 2.7)
        self.assertIn("xfade=transition=fade:duration=0.300:offset=2.700", line)
        cut = BoundaryTransition(1, "TR04", "none", 0.0, "cut")
        self.assertIsNone(xfade_filter_line(cut, "v0", "v1", 3.0))


class ColorGradeEdgeTests(unittest.TestCase):
    """覆盖 color_grade 的联系表/异常/标量温度分支（目标 ≥90%）。"""
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="grade_edge_")
        self.dir = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_scalar_temperature(self) -> None:
        rules = {"base": {"temperature": -5}}
        spec = grade_spec_from_rules(rules)
        self.assertAlmostEqual(spec.temperature_kelvin, 6500.0 + 5 * 120.0)

    def test_contact_sheet_produces_jpg(self) -> None:
        from test_material_intake import make_clip

        clips = [make_clip(self.dir, f"c{i}.mp4", duration=2.0) for i in range(2)]
        out = self.dir / "sheet.jpg"
        result = grade_contact_sheet(
            [(clips[0], 1.0), (clips[1], 1.0)],
            out,
            {"base": {"brightness": 8}},
        )
        self.assertTrue(result.is_file())
        self.assertGreater(result.stat().st_size, 1000)

    def test_apply_grade_missing_input_raises(self) -> None:
        with self.assertRaises(RuntimeError):
            apply_color_grade(
                self.dir / "missing.mp4",
                self.dir / "out.mp4",
                {"base": {"brightness": 8}},
            )

    def test_invalid_rules_mapping(self) -> None:
        with self.assertRaises(ValueError):
            grade_spec_from_rules("not-a-mapping")


if __name__ == "__main__":
    unittest.main(verbosity=2)
