"""Regression checks for acceptance_gate (SOP §17 发布前验收门禁)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from acceptance_gate import (
    check_char_limits,
    check_claims,
    check_duration,
    check_no_repeat,
    check_privacy,
    check_safe_area,
    check_transition_budget,
    run_acceptance,
)


def _make_overlay(path: Path, *, inside: bool = True) -> Path:
    """生成一张测试叠层（默认在安全区内，x>=115 y>=180 且不超右下）。"""
    image = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    if inside:
        draw.rectangle((200, 300, 800, 500), fill=(255, 255, 255, 255))
    else:
        draw.rectangle((50, 100, 900, 1400), fill=(255, 255, 255, 255))  # 越安全区左/上
    image.save(path)
    return path


class GateUnitTests(unittest.TestCase):
    def test_char_limits(self) -> None:
        violations = check_char_limits({"headline": "这条文案太长了已经超过八个字", "cta": "短句"})
        self.assertTrue(any("headline" in v for v in violations))
        self.assertFalse(any("cta" in v for v in violations))

    def test_claims_profile_banned_variants(self) -> None:
        profile = {"banned_claim_variants": {"team_size": ["近百人"]}}
        violations = check_claims(["我们团队近百人"], profile=profile)
        self.assertTrue(any("近百人" in v for v in violations))

    def test_claims_absolute_words(self) -> None:
        violations = check_claims(["绝对第一，保证效果"])
        self.assertTrue(any("绝对" in v or "第一" in v or "保证效果" in v for v in violations))

    def test_safe_area_inside(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            overlay = _make_overlay(Path(directory) / "ok.png", inside=True)
            self.assertEqual(check_safe_area([overlay]), [])

    def test_safe_area_outside(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            overlay = _make_overlay(Path(directory) / "bad.png", inside=False)
            violations = check_safe_area([overlay])
            self.assertTrue(any("越安全区" in v for v in violations))

    def test_duration(self) -> None:
        self.assertEqual(check_duration(12.1, "electronic"), [])
        self.assertTrue(check_duration(15.0, "electronic"))

    def test_no_repeat(self) -> None:
        violations = check_no_repeat(["a.mp4", "b.mp4", "a.mp4"])
        self.assertTrue(any("重复" in v for v in violations))
        self.assertEqual(check_no_repeat(["a.mp4", "b.mp4"]), [])

    def test_privacy_gate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            pool = Path(directory) / "selective"
            pool.mkdir()
            (pool / "approved_001.mp4").write_bytes(b"x")
            violations = check_privacy(
                ["customers_selective/approved_001.mp4", "raw/customer_001.mp4"],
                selective_pool_dir=pool,
            )
            self.assertTrue(any("未打码客户素材" in v for v in violations))

    def test_transition_budget(self) -> None:
        self.assertEqual(check_transition_budget(4, 12.0), [])
        self.assertTrue(check_transition_budget(5, 12.0))


class AcceptanceReportTests(unittest.TestCase):
    def test_run_acceptance_passes(self) -> None:
        report = run_acceptance(
            copy_map={"headline": "工厂短视频先试用", "cta": "看同行案例"},
            visible_texts=["工厂短视频先试用", "看同行案例"],
            overlay_paths=[],
            asset_paths=["a.mp4", "b.mp4"],
            actual_duration=12.0,
            video_type="electronic",
            transition_count=3,
        )
        self.assertTrue(report.passed)
        self.assertEqual(report.summary, "[PASS] 全部验收项通过")

    def test_run_acceptance_blocks_on_violation(self) -> None:
        report = run_acceptance(
            copy_map={"headline": "这条文案实在是太长了超过八个字啦"},
            visible_texts=["这条文案实在是太长了超过八个字啦", "绝对第一"],
            asset_paths=["a.mp4", "a.mp4"],
            actual_duration=12.0,
            video_type="electronic",
        )
        self.assertFalse(report.passed)
        self.assertTrue(any("超过上限" in b for b in report.blocked))
        self.assertTrue(any("重复" in b for b in report.blocked))


class GateEdgeTests(unittest.TestCase):
    """覆盖 acceptance_gate 的异常/边界分支（目标 ≥90%）。"""
    def test_missing_overlay_file(self) -> None:
        violations = check_safe_area([Path("/no/such/overlay.png")])
        self.assertTrue(any("叠层缺失" in v for v in violations))

    def test_blank_overlay(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            image = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
            path = Path(directory) / "blank.png"
            image.save(path)
            violations = check_safe_area([path])
            self.assertTrue(any("空白" in v for v in violations))

    def test_unreadable_overlay(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.png"
            path.write_bytes(b"not an image")
            violations = check_safe_area([path])
            self.assertTrue(any("读取失败" in v for v in violations))

    def test_claims_without_profile(self) -> None:
        violations = check_claims(["我们是最专业的团队"])
        self.assertTrue(any("绝对" in v or "最" in v for v in violations))

    def test_transition_budget_long_duration(self) -> None:
        self.assertEqual(check_transition_budget(9, 40.0), [])
        self.assertTrue(check_transition_budget(13, 40.0))  # >30s 每10s≤3 → 40s 预算 12

    def test_privacy_without_pool_dir(self) -> None:
        self.assertEqual(check_privacy(["a.mp4"], selective_pool_dir=None), [])

    def test_privacy_pool_dir_missing(self) -> None:
        violations = check_privacy(["a.mp4"], selective_pool_dir=Path("/no/such/pool"))
        self.assertTrue(any("不存在" in v for v in violations))


if __name__ == "__main__":
    unittest.main(verbosity=2)
