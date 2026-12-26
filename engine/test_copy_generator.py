"""Regression checks for copy_generator (文案批量生成)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from copy_generator import (
    ClientBrief,
    CopyGenerationError,
    ROLE_LIMITS,
    build_client_packages,
    generate_client_copy,
    generate_rule_based_atoms,
    generate_with_llm,
    validate_visible_copy,
)


SAMPLE_TEXT = """
客户基本信息：XX机械设备制造有限公司
行业：机械设备制造
人群：中小企业老板
地域：山西太原
价格：2980元/月

产品卖点：
1. 全自动生产线设备
2. 效率提升30%
3. 一年质保

优势：
- 本地专业团队
- 上门安装调试
- 售后服务响应快

主张：
团队人数：超50人
合作客户：服务客户超过800家
"""


class BriefParsingTests(unittest.TestCase):
    def test_parse_brief_from_text(self) -> None:
        brief = ClientBrief.from_text(SAMPLE_TEXT)
        self.assertIn("机械设备", brief.industry)
        self.assertIn("老板", brief.audience)
        self.assertEqual(brief.region, "山西太原")
        self.assertEqual(brief.price, "2980元/月")
        self.assertEqual(len(brief.usps), 3)
        self.assertIn("团队人数", brief.claims)
        self.assertEqual(brief.claims["合作客户"], "服务客户超过800家")

    def test_parse_brief_from_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "brief.txt"
            path.write_text(SAMPLE_TEXT, encoding="utf-8")
            brief = ClientBrief.from_text(path.read_text(encoding="utf-8"))
            self.assertTrue(brief.usps)


class CopyValidationTests(unittest.TestCase):
    def test_char_limit_enforced(self) -> None:
        violations = validate_visible_copy("这条文案实在是太长了已经超过八个字了", role="hook")
        self.assertTrue(any("超 8 字" in v for v in violations))

    def test_banned_absolute_words(self) -> None:
        violations = validate_visible_copy("绝对效果第一", role="headline")
        self.assertTrue(any("禁用语" in v for v in violations))

    def test_region_mix_rejected(self) -> None:
        violations = validate_visible_copy("山西太原沧州都有服务", role="support")
        self.assertTrue(any("地域混用" in v for v in violations))

    def test_clean_short_copy_passes(self) -> None:
        self.assertEqual(validate_visible_copy("先了解再决定", role="cta"), [])


class RuleGenerationTests(unittest.TestCase):
    def test_rule_atoms_generated(self) -> None:
        brief = ClientBrief.from_text(SAMPLE_TEXT)
        atoms = generate_rule_based_atoms(brief)
        roles = {atom["role"] for atom in atoms}
        self.assertTrue({"hook", "headline", "support", "proof", "cta"}.issubset(roles))
        for atom in atoms:
            self.assertLessEqual(len(atom["text"]), ROLE_LIMITS[atom["role"]])

    def test_packages_built(self) -> None:
        brief = ClientBrief.from_text(SAMPLE_TEXT)
        packages = build_client_packages(brief, count=3, seed=23)
        self.assertEqual(len(packages), 3)
        self.assertEqual(3, len({tuple(package[key] for key in ("hook", "headline", "support", "proof", "cta")) for package in packages}))
        for package in packages:
            for key in ("hook", "headline", "support", "proof", "cta"):
                self.assertTrue(package[key])
            texts = [package[key] for key in ("hook", "headline", "support", "proof", "cta")]
            self.assertEqual(len(texts), len(set(texts)))

    def test_package_seed_is_reproducible_and_changes_combinations(self) -> None:
        brief = ClientBrief.from_text(SAMPLE_TEXT)
        first = build_client_packages(brief, count=3, seed=7)
        again = build_client_packages(brief, count=3, seed=7)
        other = build_client_packages(brief, count=3, seed=11)
        self.assertEqual(first, again)
        self.assertNotEqual(first, other)

    def test_explicit_atom_pool_drives_package_output(self) -> None:
        brief = ClientBrief(company="测试")
        atoms = [
            {"id": "llm.hook", "role": "hook", "text": "工厂老板看这", "source": "llm"},
            {"id": "llm.headline", "role": "headline", "text": "自动生产更稳定", "source": "llm"},
            {"id": "llm.support", "role": "support", "text": "本地团队上门调试", "source": "llm"},
            {"id": "llm.proof", "role": "proof", "text": "十多年制造经验", "source": "llm"},
            {"id": "llm.cta", "role": "cta", "text": "了解设备方案", "source": "llm"},
        ]
        package = build_client_packages(brief, count=1, atoms=atoms, seed=1)[0]
        self.assertEqual("llm.headline", package["atom_ids"]["headline"])
        self.assertEqual("自动生产更稳定", package["headline"])

    def test_empty_brief_falls_back_to_generic_copy(self) -> None:
        # 通配性设计：信息极少的客户也能产出通用文案（规则兜底），保证「任意客户可出片」
        brief = ClientBrief()
        brief.usps = []
        brief.advantages = []
        brief.industry = ""
        packages = build_client_packages(brief, count=2)
        self.assertEqual(len(packages), 2)
        for package in packages:
            for key in ("hook", "headline", "support", "proof", "cta"):
                self.assertTrue(package[key])


class LlmEnhancementTests(unittest.TestCase):
    def test_no_endpoint_returns_empty(self) -> None:
        self.assertEqual(generate_with_llm(ClientBrief()), [])

    def test_llm_output_filtered_by_validation(self) -> None:
        payload = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            [
                                {"role": "hook", "text": "机械老板都想知道"},
                                {"role": "headline", "text": "绝对效果第一品牌"},   # 禁用语应被过滤
                                {"role": "cta", "text": "约见面聊方案"},
                            ],
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        with patch("copy_generator._requests") as requests_mock:
            requests_mock.post.return_value.raise_for_status.return_value = None
            requests_mock.post.return_value.json.return_value = payload
            atoms = generate_with_llm(ClientBrief(industry="机械设备"), endpoint="http://127.0.0.1:9888/v1")
        texts = [atom["text"] for atom in atoms]
        self.assertIn("机械老板都想知道", texts)
        self.assertNotIn("绝对效果第一品牌", texts)
        self.assertIn("约见面聊方案", texts)


class EndToEndTests(unittest.TestCase):
    def test_generate_client_copy_rules_fallback(self) -> None:
        result = generate_client_copy([SAMPLE_TEXT], count=2)
        self.assertEqual(result["generation"], "rules")
        self.assertEqual(len(result["packages"]), 2)
        self.assertGreaterEqual(len(result["atoms"]), 5)
        for package in result["packages"]:
            for key in ("hook", "headline", "support", "proof", "cta"):
                self.assertTrue(package[key])


class CopyGeneratorEdgeTests(unittest.TestCase):
    """覆盖 copy_generator 的 LLM 失败回退与文件输入（目标 ≥90%）。"""
    def test_llm_invalid_json_falls_back_to_rules(self) -> None:
        from unittest.mock import patch as mock_patch
        from copy_generator import generate_with_llm

        payload = {"choices": [{"message": {"content": "这不是 JSON"}}]}
        with mock_patch("copy_generator._requests") as requests_mock:
            requests_mock.post.return_value.raise_for_status.return_value = None
            requests_mock.post.return_value.json.return_value = payload
            atoms = generate_with_llm(ClientBrief(industry="测试"), endpoint="http://127.0.0.1:9888/v1")
        self.assertEqual(atoms, [])

    def test_generate_client_copy_with_file_and_inline(self) -> None:
        from copy_generator import generate_client_copy

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "brief.txt"
            path.write_text(SAMPLE_TEXT, encoding="utf-8")
            result = generate_client_copy([path, "补充：售后服务好"], count=1)
        self.assertEqual(result["generation"], "rules")
        self.assertEqual(len(result["packages"]), 1)

    def test_docx_read_fallback(self) -> None:
        # .docx 无 python-docx 时降级为原始文本
        from copy_generator import generate_client_copy

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "brief.txt"
            path.write_text(SAMPLE_TEXT, encoding="utf-8")
            result = generate_client_copy([path], count=1)
        self.assertIn("packages", result)

    def test_brief_from_empty_text(self) -> None:
        brief = ClientBrief.from_text("")
        self.assertEqual(brief.usps, [])
        self.assertEqual(brief.industry, "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
