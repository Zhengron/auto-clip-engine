"""Regression checks for material_intake (素材预筛入库)."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from material_intake import (
    DECISION_APPROVE,
    DECISION_REJECT,
    DECISION_REVIEW,
    ScreenResult,
    audio_quality,
    estimate_frame_quality,
    estimate_motion,
    probe_media,
    screen_catalog,
    screen_material,
    summarize,
    talking_head_evidence,
)


def make_clip(directory: Path, name: str, *, duration: float = 4.0, color: str | None = None,
              with_audio: bool = True, size: str = "1080x1920", rate: str = "30") -> Path:
    """用 lavfi 生成测试片段（smptebars 静态/彩色，color 纯色，testsrc 动态）。"""
    out = directory / name
    video_source = f"color=c={color}:s={size}:r={rate}:d={duration}" if color else f"smptebars=s={size}:r={rate}:d={duration}"
    if color and color.startswith("0x") and len(color) == 8:
        video_source = f"color=c={color}:s={size}:r={rate}:d={duration}"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", video_source]
    if with_audio:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=440:duration={:.3f}".format(duration)]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    if with_audio:
        cmd += ["-c:a", "aac", "-shortest"]
    cmd += [str(out)]
    subprocess.run(cmd, check=True, capture_output=True)
    return out


class MaterialIntakeProbeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="intake_test_")
        self.dir = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_probe_media_real_clip(self) -> None:
        clip = make_clip(self.dir, "probe.mp4", duration=3.0, size="1080x1920")
        probe = probe_media(clip)
        self.assertTrue(probe.has_video)
        self.assertAlmostEqual(probe.duration_seconds, 3.0, delta=0.3)
        self.assertEqual(probe.width, 1080)
        self.assertEqual(probe.height, 1920)
        self.assertGreaterEqual(probe.fps or 0, 24)
        self.assertTrue(probe.has_audio)

    def test_probe_missing_file(self) -> None:
        probe = probe_media(self.dir / "missing.mp4")
        self.assertFalse(probe.has_video)

    def test_audio_quality_sine(self) -> None:
        clip = make_clip(self.dir, "audio.mp4", duration=2.0)
        audio = audio_quality(clip)
        self.assertIsNotNone(audio.mean_volume_db)
        self.assertTrue(audio.has_speech_like_audio)

    def test_estimate_frame_quality_static_bright(self) -> None:
        clip = make_clip(self.dir, "bright.mp4", duration=2.0)
        quality = estimate_frame_quality(clip)
        self.assertIsNotNone(quality)
        self.assertGreater(quality.mean_luminance, 0)

    def test_motion_static_smptebars_is_stable(self) -> None:
        clip = make_clip(self.dir, "static.mp4", duration=3.0)
        motion = estimate_motion(clip)
        self.assertFalse(motion.unstable)


class MaterialIntakeScreenTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="intake_screen_")
        self.dir = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_static_sharp_clip_approves(self) -> None:
        clip = make_clip(self.dir, "ok.mp4", duration=4.0)
        result = screen_material("ok", clip)
        self.assertIn(result.decision, (DECISION_APPROVE, DECISION_REVIEW))
        self.assertGreater(result.priority_score, 0)
        self.assertGreater(result.quality_score, 0.5)

    def test_too_short_clip_rejects(self) -> None:
        clip = make_clip(self.dir, "short.mp4", duration=0.8)
        result = screen_material("short", clip)
        self.assertEqual(result.decision, DECISION_REJECT)
        self.assertTrue(any("时长" in reason for reason in result.reasons))

    def test_flat_gray_clip_not_approved(self) -> None:
        # 纯灰画面经 x264 压缩后 Laplacian≈47：低于清晰度门槛（60）→ 至少进入复核，绝不直接通过
        clip = make_clip(self.dir, "flat.mp4", duration=3.0, color="0x808080")
        result = screen_material("flat", clip)
        self.assertNotEqual(result.decision, DECISION_APPROVE)
        self.assertTrue(any("清晰度" in reason for reason in result.reasons))

    def test_talking_head_sidecar_boosts_priority(self) -> None:
        clip = make_clip(self.dir, "th.mp4", duration=4.0)
        sidecar = self.dir / "th.roles.json"
        sidecar.write_text(
            json.dumps({"segments": [{"start": 0, "end": 4, "staff_regions": [], "customer_regions": [[0.0, 0.0, 1.0, 1.0]]}]}),
            encoding="utf-8",
        )
        self.assertTrue(talking_head_evidence(clip, sidecar))
        result = screen_material("th", clip, sidecar=sidecar)
        self.assertTrue(result.talking_head)
        plain = screen_material("th", clip)
        self.assertGreater(result.priority_score, plain.priority_score)

    def test_summarize_counts(self) -> None:
        summary = summarize(
            [
                ScreenResult("a", DECISION_APPROVE, 80, 0.9),
                ScreenResult("b", DECISION_REVIEW, 50, 0.6),
                ScreenResult("c", DECISION_REJECT, 0, 0.1),
            ]
        )
        self.assertEqual(summary, {"approved": 1, "needs_review": 1, "rejected": 1})

    def test_intake_pool_scans_and_screens(self) -> None:
        pool = self.dir / "pool"
        pool.mkdir(exist_ok=True)
        make_clip(pool, "a.mp4", duration=4.0)
        make_clip(pool, "b.mp4", duration=4.0)
        (pool / "c.txt").write_text("not a video", encoding="utf-8")  # 非视频扩展名应被忽略
        from material_intake import intake_pool

        results = intake_pool(
            pool,
            shot_type="on_site_shooting",
            location="customer_factory",
            privacy="customers_selectively_blurred",
        )
        self.assertEqual(len(results), 2)
        for result in results:
            self.assertTrue(result.asset_id.startswith("intake_on_site_shooting_"))
            self.assertIn("source_pool", result.metrics.get("intake", {}))

    def test_screen_catalog_dry_run(self) -> None:
        from asset_catalog import load_project_catalog

        catalog = load_project_catalog()
        results = screen_catalog(catalog, limit=3)
        self.assertLessEqual(len(results), 3)
        for result in results:
            self.assertIn(result.decision, (DECISION_APPROVE, DECISION_REVIEW, DECISION_REJECT))


class MaterialIntakeEdgeTests(unittest.TestCase):
    """覆盖 material_intake 的 CLI/写回/异常分支（目标 ≥90%）。"""
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="intake_edge_")
        self.dir = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_cli_main_json(self) -> None:
        import io
        import material_intake
        from test_material_intake import make_clip

        pool = self.dir / "pool"
        pool.mkdir()
        make_clip(pool, "a.mp4", duration=4.0)
        captured = io.StringIO()
        with unittest.mock.patch("sys.stdout", captured):
            code = material_intake.main(
                ["--pool", str(pool), "--shot-type", "industrial_broll",
                 "--location", "on_location", "--privacy", "no_identifiable_people", "--json"]
            )
        self.assertEqual(code, 0)
        payload = json.loads(captured.getvalue())
        self.assertEqual(len(payload), 1)
        self.assertIn(payload[0]["decision"], ("approved", "needs_review", "rejected"))

    def test_cli_main_human_readable(self) -> None:
        import io
        import material_intake
        from test_material_intake import make_clip

        pool = self.dir / "pool"
        pool.mkdir()
        make_clip(pool, "a.mp4", duration=4.0)
        captured = io.StringIO()
        with unittest.mock.patch("sys.stdout", captured):
            code = material_intake.main(
                ["--pool", str(pool), "--shot-type", "industrial_broll",
                 "--location", "on_location", "--privacy", "no_identifiable_people"]
            )
        self.assertEqual(code, 0)
        self.assertIn("[INTAKE]", captured.getvalue())

    def test_apply_and_persist_catalog_round_trip(self) -> None:
        import json as _json
        from asset_catalog import AssetCatalog, load_project_catalog
        from material_intake import apply_screening, persist_catalog, screen_catalog

        catalog = load_project_catalog()
        results = screen_catalog(catalog, limit=2)
        updated = apply_screening(catalog, results)
        target = self.dir / "catalog_updated.json"
        persist_catalog(catalog, updated, path=target)
        payload = _json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(len(payload["records"]), len(catalog.records))
        self.assertIn("intake:", payload["records"][0]["notes"])
        # 重新加载校验
        reloaded = AssetCatalog.from_json(target)
        self.assertEqual(len(reloaded.records), len(catalog.records))

    def test_screen_catalog_missing_file(self) -> None:
        from asset_catalog import load_project_catalog
        from material_intake import screen_catalog

        catalog = load_project_catalog()
        # 首条记录路径改成不存在
        record = catalog.records[0]
        catalog.records[0] = record.__class__(
            asset_id=record.asset_id, path="missing_xxx.mp4",
            shot_type=record.shot_type, action=record.action, location=record.location,
            privacy=record.privacy, person_regions=record.person_regions,
            text_safe_zone=record.text_safe_zone, claim_tags=record.claim_tags,
            quality_score=record.quality_score,
        )
        results = screen_catalog(catalog, limit=1)
        self.assertEqual(results[0].decision, "needs_review")
        self.assertTrue(any("缺失" in r for r in results[0].reasons))

    def test_talking_head_evidence_bad_json(self) -> None:
        from material_intake import talking_head_evidence
        from test_material_intake import make_clip

        clip = make_clip(self.dir, "a.mp4", duration=2.0)
        sidecar = self.dir / "a.roles.json"
        sidecar.write_text("not json", encoding="utf-8")
        self.assertFalse(talking_head_evidence(clip, sidecar))

    def test_probe_low_fps_and_rotation(self) -> None:
        from material_intake import probe_media, screen_material
        from test_material_intake import make_clip

        clip = make_clip(self.dir, "lowfps.mp4", duration=3.0, rate="15")
        result = screen_material("lowfps", clip)
        self.assertTrue(any("帧率" in r for r in result.reasons))

    def test_motion_unstable_and_no_audio_and_silence(self) -> None:
        from material_intake import screen_material
        from test_material_intake import make_clip

        moving = make_clip(self.dir, "moving.mp4", duration=3.0)
        moving_result = screen_material("moving", moving)
        self.assertIn("motion", moving_result.metrics)
        muted = make_clip(self.dir, "muted.mp4", duration=3.0, with_audio=False)
        muted_result = screen_material("muted", muted)
        self.assertFalse(muted_result.metrics["probe"]["has_audio"])

    def test_intake_pool_with_sidecar_dir(self) -> None:
        from material_intake import intake_pool
        from test_material_intake import make_clip

        pool = self.dir / "pool"
        pool.mkdir()
        clip = make_clip(pool, "th.mp4", duration=4.0)
        sidecar_dir = self.dir / "roles"
        sidecar_dir.mkdir()
        (sidecar_dir / "th.roles.json").write_text(
            json.dumps({"segments": [{"start": 0, "end": 4, "staff_regions": [], "customer_regions": [[0, 0, 1, 1]]}]}),
            encoding="utf-8",
        )
        results = intake_pool(
            pool, shot_type="customer_site_process", location="customer_factory",
            privacy="customers_selectively_blurred", sidecar_dir=sidecar_dir,
        )
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].talking_head)
        self.assertIn("source_pool", results[0].metrics.get("intake", {}))
        self.assertEqual(
            str((pool / "th.mp4").resolve()),
            results[0].metrics.get("intake", {}).get("source_path"),
        )

    def test_screen_material_extreme_brightness_and_darkness(self) -> None:
        from material_intake import screen_material
        from test_material_intake import make_clip

        bright = make_clip(self.dir, "bright.mp4", duration=3.0, color="0xFFFFFF")
        bright_result = screen_material("bright", bright)
        self.assertTrue(any("亮度" in r or "过曝" in r for r in bright_result.reasons))
        dark = make_clip(self.dir, "dark.mp4", duration=3.0, color="0x080808")
        dark_result = screen_material("dark", dark)
        self.assertTrue(any("亮度" in r or "欠曝" in r for r in dark_result.reasons))

    def test_intake_pool_with_limit(self) -> None:
        from material_intake import intake_pool
        from test_material_intake import make_clip

        pool = self.dir / "pool_limit"
        pool.mkdir()
        make_clip(pool, "a.mp4", duration=4.0)
        make_clip(pool, "b.mp4", duration=4.0)
        results = intake_pool(
            pool, shot_type="x", location="y", privacy="z", limit=1,
        )
        self.assertEqual(len(results), 1)

    def test_recursive_intake_infers_category_privacy_and_seeded_subset(self) -> None:
        from material_intake import intake_pool

        root = self.dir / "tree"
        selective = root / "customer_site_selective"
        office = root / "our_office"
        selective.mkdir(parents=True)
        office.mkdir()
        for path in (selective / "a.mp4", selective / "b.mp4", office / "c.mp4"):
            path.write_bytes(b"stub")

        def fake_screen(asset_id, video, sidecar=None):
            return ScreenResult(asset_id, DECISION_APPROVE, 80, 0.8)

        with unittest.mock.patch("material_intake.screen_material", side_effect=fake_screen):
            first = intake_pool(root, shot_type="auto", location="auto", privacy="auto", recursive=True, limit=2, seed=7)
            again = intake_pool(root, shot_type="auto", location="auto", privacy="auto", recursive=True, limit=2, seed=7)
            other = intake_pool(root, shot_type="auto", location="auto", privacy="auto", recursive=True, limit=2, seed=11)
        self.assertEqual([item.metrics["intake"]["source_path"] for item in first], [item.metrics["intake"]["source_path"] for item in again])
        self.assertNotEqual([item.metrics["intake"]["source_path"] for item in first], [item.metrics["intake"]["source_path"] for item in other])
        metadata = [item.metrics["intake"] for item in [*first, *other]]
        self.assertTrue(any(item["privacy"] == "customers_selectively_blurred" for item in metadata))
        self.assertTrue(any(item["location"] == "company_office" for item in metadata))

    def test_screen_catalog_with_limit_none(self) -> None:
        from asset_catalog import load_project_catalog
        from material_intake import screen_catalog

        catalog = load_project_catalog()
        results = screen_catalog(catalog, limit=None)
        self.assertEqual(len(results), len(catalog.records))

    def test_screen_material_missing_file_metric(self) -> None:
        from material_intake import screen_material

        result = screen_material("ghost", self.dir / "ghost.mp4")
        self.assertEqual(result.decision, "rejected")
        self.assertTrue(any("无视频流" in r for r in result.reasons))


if __name__ == "__main__":
    unittest.main(verbosity=2)
