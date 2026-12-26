"""storyboard_planner 分镜生成器测试。"""
from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from pathlib import Path

import storyboard_planner as sp


@dataclass
class FakeAsset:
    asset_id: str
    shot_type: str
    semantic_tags: tuple = ()
    priority_score: float = 70.0
    metrics: dict = field(default_factory=lambda: {"intake": {"source_path": "clip_x.mp4"}})

    def get(self, key, default=None):
        return getattr(self, key, default)


def _assets(n: int = 5) -> list[FakeAsset]:
    types = ["production_line", "product_closeup", "workshop", "factory_exterior", "talking_head"]
    return [FakeAsset(f"A{i}", types[i % len(types)], priority_score=90 - i * 5,
                      metrics={"intake": {"source_path": f"clip_{i}.mp4"}}) for i in range(n)]


class SentenceDurationTest(unittest.TestCase):
    def test_short_text_minimum(self):
        self.assertEqual(sp.estimate_sentence_duration("好"), sp.MIN_SCENE_SECONDS)

    def test_long_text_capped(self):
        long = "这是一个非常长的句子" * 10
        self.assertLessEqual(sp.estimate_sentence_duration(long), sp.MAX_SCENE_SECONDS)

    def test_beat_alignment(self):
        d = sp.estimate_sentence_duration("工厂直供起重设备", bpm=110.0)  # 拍长 0.545
        beat = 60.0 / 110.0
        self.assertAlmostEqual(d, round(d / beat) * beat, places=2)


class StoryboardTest(unittest.TestCase):
    def test_structure_and_duration(self):
        pkg = {"hook": "老板最怕没效果", "headline": "工厂直供起重设备",
               "support": "车间生产线全自动化", "proof": "服务千家客户", "cta": "后台联系试机"}
        plan = sp.build_storyboard(pkg, _assets(), bpm=110.0, target_duration=12.0)
        self.assertEqual(len(plan.scenes), 4)
        self.assertAlmostEqual(plan.duration, 12.0, delta=0.5)
        # 段长递增递减合理性：开场镜最长（版式密集）
        self.assertGreater(plan.scenes[0]["duration"], plan.scenes[2]["duration"])
        # start/end 连续
        for i in range(1, len(plan.scenes)):
            self.assertAlmostEqual(plan.scenes[i]["start"], plan.scenes[i - 1]["end"], places=2)

    def test_layouts_assigned(self):
        pkg = {"headline": "工厂直供", "support": "自动化生产线", "proof": "千家客户", "cta": "联系试机"}
        plan = sp.build_storyboard(pkg, _assets(), bpm=94.0, target_duration=13.0)
        layouts = [s.get("layout") for s in plan.scenes]
        self.assertEqual(layouts[0], "split_main_bottom3")   # 开场版式密集
        self.assertIn("half_sku", layouts)                   # 中段参数条

    def test_semantic_asset_matching(self):
        """'车间生产线' 句应选 production_line 素材。"""
        pkg = {"headline": "车间生产线自动化", "support": "产品", "proof": "客户", "cta": "联系"}
        assets = _assets()
        plan = sp.build_storyboard(pkg, assets, target_duration=12.0)
        opening = plan.scenes[0]
        self.assertIn("clip_0.mp4", opening["media"])  # A0 = production_line

    def test_no_duplicate_when_enough_assets(self):
        pkg = {"headline": "一", "support": "二", "proof": "三", "cta": "四"}
        plan = sp.build_storyboard(pkg, _assets(5), target_duration=12.0)
        medias = [s["media"] for s in plan.scenes]
        self.assertEqual(len(set(medias)), len(medias))

    def test_empty_assets_raises(self):
        with self.assertRaises(ValueError):
            sp.build_storyboard({"headline": "x"}, [])

    def test_profile_override_layouts(self):
        profile = {"planning": {"layouts": [{"scene_index": 1, "atom": "half_sku"}]}}
        pkg = {"headline": "一", "support": "二", "proof": "三", "cta": "四"}
        plan = sp.build_storyboard(pkg, _assets(4), profile=profile, target_duration=12.0)
        self.assertEqual(plan.scenes[1].get("layout"), "half_sku")
        self.assertIsNone(plan.scenes[0].get("layout"))

    def test_style_recipe_drives_layout_rhythm_and_metadata(self):
        pkg = {"headline": "一", "support": "二", "proof": "三", "cta": "四"}
        recipe = {"recipe_id": "SR-T", "layout": "half_sku", "rhythm": "cta_hold", "rhythm_weights": [1, 1, 1, 2]}
        plan = sp.build_storyboard(pkg, _assets(4), target_duration=12.0, seed=3, style_recipe=recipe)
        self.assertEqual("SR-T", plan.style_recipe["recipe_id"])
        self.assertEqual("half_sku", plan.scenes[2]["layout"])
        self.assertGreater(plan.scenes[-1]["duration"], plan.scenes[1]["duration"])
        self.assertTrue(all("copy_text" in scene and "asset_match" in scene for scene in plan.scenes))

    def test_dict_assets_and_asset_shortage_fallback(self):
        assets = [{"asset_id": "only", "shot_type": "", "semantic_tags": [], "priority_score": 1, "source_path": "only.mp4"}]
        pkg = {"headline": "无匹配一", "support": "无匹配二", "proof": "无匹配三", "cta": "无匹配四"}
        plan = sp.build_storyboard(pkg, assets, target_duration=12.0, seed=9)
        self.assertEqual(4, len(plan.scenes))
        self.assertEqual({"only.mp4"}, {scene["source_path"] for scene in plan.scenes})

    def test_profile_semantic_dictionary_is_used(self):
        profile = {"copy_semantic_dict": {"factory_scene": ["定制词"]}, "planning": {}}
        assets = [FakeAsset("factory", "production_line", metrics={"intake": {"source_path": "factory.mp4"}}), FakeAsset("other", "product_closeup", metrics={"intake": {"source_path": "other.mp4"}})]
        plan = sp.build_storyboard({"headline": "定制词"}, assets, profile=profile, target_duration=4.0)
        self.assertEqual("factory.mp4", plan.scenes[0]["source_path"])


class PackageEdgeTest(unittest.TestCase):
    def test_minimal_package(self):
        plan = sp.build_storyboard({"headline": "工厂直供"}, _assets(2), target_duration=8.0)
        self.assertGreaterEqual(len(plan.scenes), 1)
        self.assertAlmostEqual(plan.duration, 8.0, delta=0.5)


if __name__ == "__main__":
    unittest.main()
