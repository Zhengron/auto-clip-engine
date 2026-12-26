"""semantic_visual_matcher 语义-画面匹配器测试。"""
from __future__ import annotations

import unittest

import semantic_visual_matcher as svm


class ClassifySegmentTest(unittest.TestCase):
    def test_product_showcase(self):
        c = svm.classify_segment("这台设备日产能五百件，效率提升明显")
        self.assertIn("spec", c.roles)          # 产能/效率 → 参数
        self.assertIn("product_showcase", c.roles)  # 设备 → 产品
        self.assertGreater(c.confidence, 0.0)

    def test_factory_scene(self):
        c = svm.classify_segment("车间里都是咱们的生产线")
        self.assertIn("factory_scene", c.roles)

    def test_cta(self):
        c = svm.classify_segment("想了解可以后台联系我")
        self.assertIn("cta", c.roles)

    def test_empty_and_garbage(self):
        self.assertEqual(svm.classify_segment("").roles, [])
        self.assertEqual(svm.classify_segment(None).roles, [])
        self.assertEqual(svm.classify_segment("嗯嗯嗯").roles, [])  # 无命中关键词

    def test_custom_dictionary_override(self):
        custom = {"custom_role": ("专用词",)}
        c = svm.classify_segment("这里是专用词", dictionary=custom)
        self.assertIn("custom_role", c.roles)


class AssetRoleScoreTest(unittest.TestCase):
    def test_shot_type_mapping(self):
        s = svm.asset_role_score({"shot_type": "production_line"})
        self.assertGreater(s.get("factory_scene", 0), 0)

    def test_semantic_tag_mapping(self):
        s = svm.asset_role_score({"shot_type": "talking_head", "semantic_tags": ["message:cta"]})
        self.assertGreater(s.get("cta", 0), 0)

    def test_unknown_tags_zero(self):
        s = svm.asset_role_score({"shot_type": "weird_type"})
        self.assertEqual(s, {})


class MatchTest(unittest.TestCase):
    def test_ranked_candidates(self):
        c = svm.classify_segment("车间里都是咱们的生产线，效率提升明显")
        assets = [
            {"asset_id": "A1", "shot_type": "production_line", "priority_score": 80},
            {"asset_id": "A2", "shot_type": "product_closeup", "priority_score": 70},
            {"asset_id": "A3", "shot_type": "talking_head", "priority_score": 90},
        ]
        candidates = svm.match_segment_to_assets(c, assets)
        self.assertEqual(candidates[0].asset_id, "A1")   # 生产线语义应命中 production_line
        self.assertGreater(candidates[0].score, candidates[1].score)

    def test_no_role_no_hard_fail(self):
        c = svm.classify_segment("嗯嗯")
        assets = [{"asset_id": "A1", "shot_type": "production_line"}]
        candidates = svm.match_segment_to_assets(c, assets)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].score, 0.0)  # 兜底：不硬失败

    def test_priority_tiebreak(self):
        """同为 factory_scene 素材时，优先级高的排前。"""
        c = svm.classify_segment("车间里的生产线")
        assets = [
            {"asset_id": "LOW", "shot_type": "production_line", "priority_score": 60},
            {"asset_id": "HIGH", "shot_type": "production_line", "priority_score": 95},
        ]
        candidates = svm.match_segment_to_assets(c, assets)
        self.assertEqual(candidates[0].asset_id, "HIGH")

    def test_match_transcript_full(self):
        segments = [{"text": "车间里的生产线", "start": 0.0}, {"text": "想了解联系我", "start": 1.0}]
        assets = [{"asset_id": "A1", "shot_type": "production_line"}, {"asset_id": "A2", "shot_type": "talking_head"}]
        out = svm.match_transcript(segments, assets)
        self.assertEqual(len(out), 2)
        self.assertIn("candidates", out[0])
        self.assertEqual(out[0]["candidates"][0]["asset_id"], "A1")


if __name__ == "__main__":
    unittest.main()
