"""Regression coverage for strict semantic asset selection and finished-frame QA."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from asset_catalog import (
    AssetCatalog,
    AssetCatalogValidationError,
    AssetRecord,
    NoMatchingAssetError,
    load_project_catalog,
)
from final_frame_qa import (
    QAApprovalError,
    QACheckRegistry,
    build_final_frame_extraction_plan,
    extract_composite_frames,
    record_manual_approval,
    run_final_frame_qa,
)


def _record(
    asset_id: str,
    *,
    shot_type: str = "customer_site_process",
    action: list[str] | None = None,
    location: str = "customer_factory",
    privacy: str = "customers_selectively_blurred",
    claim_tags: list[str] | None = None,
    quality_score: float = 0.9,
    review_status: str = "approved",
) -> AssetRecord:
    return AssetRecord.from_mapping(
        {
            "id": asset_id,
            "path": f"processed/{asset_id}.mp4",
            "shot_type": shot_type,
            "action": action or ["onsite_filming"],
            "location": location,
            "privacy": privacy,
            "person_regions": [{"role": "customer", "region": [0.1, 0.1, 0.2, 0.2]}],
            "text_safe_zone": [0.1, 0.1, 0.8, 0.4],
            "claim_tags": claim_tags or ["onsite_service", "customer_case"],
            "quality_score": quality_score,
            "review_status": review_status,
        }
    )


class AssetCatalogTests(unittest.TestCase):
    def test_selector_requires_semantic_match_and_ranks_quality(self) -> None:
        lower = _record("customer_lower", quality_score=0.72)
        higher = _record("customer_higher", quality_score=0.96)
        unrelated = _record(
            "office_match_but_wrong_type",
            shot_type="office_workflow",
            claim_tags=["onsite_service", "customer_case"],
            quality_score=1.0,
        )
        catalog = AssetCatalog([lower, higher, unrelated])

        selected = catalog.select_one(
            {
                "shot_type": "customer_site_process",
                "action": "onsite_filming",
                "location": "customer_factory",
                "privacy": "customers_selectively_blurred",
                "claim_tags": ["customer_case"],
                "min_quality_score": 0.7,
                "require_text_safe_zone": True,
            }
        )

        self.assertEqual(selected.asset_id, "customer_higher")

    def test_selector_never_crosses_requested_shot_type(self) -> None:
        catalog = AssetCatalog(
            [
                _record(
                    "broll_only",
                    shot_type="industrial_broll",
                    action=["product_detail"],
                    privacy="no_identifiable_people",
                    claim_tags=["product_advantage"],
                )
            ]
        )

        with self.assertRaises(NoMatchingAssetError) as raised:
            catalog.select_one(
                {
                    "shot_type": "customer_site_process",
                    "claim_tags": ["product_advantage"],
                }
            )

        message = str(raised.exception)
        self.assertIn("customer_site_process", message)
        self.assertIn("No cross-category fallback", message)
        self.assertEqual(raised.exception.records_in_requested_types, 0)

    def test_visual_brief_must_name_shot_type(self) -> None:
        catalog = AssetCatalog([_record("customer")])
        with self.assertRaises(AssetCatalogValidationError):
            catalog.select_one({"claim_tags": ["customer_case"]})

    def test_starter_catalog_is_explicitly_intake_only(self) -> None:
        catalog = load_project_catalog()
        self.assertGreaterEqual(len(catalog.records), 3)
        with self.assertRaises(NoMatchingAssetError) as raised:
            catalog.select_one(
                {
                    "shot_type": "industrial_broll",
                    "require_approved": True,
                },
                require_existing_path=True,
            )
        self.assertIn("not_approved", str(raised.exception))


class FinalFrameQATests(unittest.TestCase):
    SCENES = [
        {
            "scene_id": "E01",
            "start": 0,
            "duration": 3,
            "template_variant": "impact",
            "expected": {"copy": ["hook"], "geometry": "impact_v1"},
        },
        {
            "scene_id": "E02",
            "start": 3,
            "duration": 3,
            "template_variant": "evidence",
            "expected": {"copy": ["proof"], "geometry": "evidence_v1"},
        },
    ]

    def test_plan_has_first_middle_end_for_each_timed_scene(self) -> None:
        plan = build_final_frame_extraction_plan("candidate.mp4", self.SCENES)

        self.assertEqual(len(plan.samples), 6)
        self.assertEqual(plan.samples[0].frame_id, "E01:first")
        self.assertAlmostEqual(plan.samples[0].timestamp_seconds, 0.36)
        self.assertEqual(plan.samples[-1].frame_id, "E02:end")
        self.assertAlmostEqual(plan.samples[-1].timestamp_seconds, 5.64)
        self.assertEqual(plan.samples[-1].template_id, "evidence")

    def test_structure_validation_runs_without_ocr_or_ffmpeg(self) -> None:
        with tempfile.TemporaryDirectory() as raw_temp:
            result = run_final_frame_qa(
                "candidate.mp4",
                self.SCENES,
                raw_temp,
                extract_frames=False,
            )
            payload = json.loads(result.manifest_path.read_text(encoding="utf-8"))

        statuses = {check["check_id"]: check["status"] for check in payload["checks"]}
        self.assertEqual(statuses["structure"], "pass")
        self.assertEqual(statuses["ocr"], "skipped")
        self.assertEqual(statuses["contrast"], "skipped")
        self.assertEqual(payload["release_status"], "review_required")
        self.assertEqual(payload["manual_approval"]["status"], "pending")

    def test_custom_plugin_and_manual_approval_are_recorded(self) -> None:
        registry = QACheckRegistry()
        registry.register(
            "contrast",
            lambda context: {
                "status": "pass",
                "summary": "Measured text/background contrast is sufficient",
                "details": {"frame_count": len(context.plan.samples)},
            },
        )
        with tempfile.TemporaryDirectory() as raw_temp:
            result = run_final_frame_qa(
                "candidate.mp4",
                self.SCENES,
                raw_temp,
                extract_frames=False,
                registry=registry,
            )
            approved = record_manual_approval(
                result.manifest_path,
                reviewer="qa_reviewer",
                decision="approved",
                notes="Gold-frame comparison completed.",
            )

        statuses = {check["check_id"]: check["status"] for check in approved["checks"]}
        self.assertEqual(statuses["contrast"], "pass")
        self.assertEqual(approved["manual_approval"]["reviewer"], "qa_reviewer")
        self.assertEqual(approved["release_status"], "approved")

    def test_failed_plugin_blocks_manual_approval(self) -> None:
        registry = QACheckRegistry()
        registry.register("template_geometry", lambda _: False)
        with tempfile.TemporaryDirectory() as raw_temp:
            result = run_final_frame_qa(
                "candidate.mp4",
                self.SCENES,
                raw_temp,
                extract_frames=False,
                registry=registry,
            )
            with self.assertRaises(QAApprovalError):
                record_manual_approval(
                    result.manifest_path,
                    reviewer="qa_reviewer",
                    decision="approved",
                )

    def test_ffmpeg_extraction_contract_uses_final_video_and_all_samples(self) -> None:
        plan = build_final_frame_extraction_plan("candidate.mp4", self.SCENES)
        commands: list[list[str]] = []
        with tempfile.TemporaryDirectory() as raw_temp:
            temp_dir = Path(raw_temp)
            video_path = temp_dir / "candidate.mp4"
            video_path.write_bytes(b"placeholder final mp4")
            plan = build_final_frame_extraction_plan(video_path, self.SCENES)

            def fake_ffmpeg(command: list[str]) -> subprocess.CompletedProcess[str]:
                commands.append(command)
                target = Path(command[-1])
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"frame")
                return subprocess.CompletedProcess(command, 0, "", "")

            frames = extract_composite_frames(
                plan,
                temp_dir / "frames",
                ffmpeg_bin="ffmpeg-test",
                runner=fake_ffmpeg,
            )

        self.assertEqual(len(frames), len(plan.samples))
        self.assertEqual(len(commands), len(plan.samples))
        self.assertTrue(all(command[0] == "ffmpeg-test" for command in commands))
        self.assertTrue(all(command[command.index("-i") + 1].endswith("candidate.mp4") for command in commands))
        self.assertTrue(all("-ss" in command and "-frames:v" in command for command in commands))

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is required for real composite-frame smoke coverage")
    def test_real_ffmpeg_sampling_creates_contact_sheet(self) -> None:
        with tempfile.TemporaryDirectory() as raw_temp:
            temp_dir = Path(raw_temp)
            candidate = temp_dir / "candidate.mp4"
            make_video = [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "color=c=0x274c77:s=1080x1920:r=10",
                "-t",
                "6",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(candidate),
            ]
            subprocess.run(make_video, check=True, capture_output=True, text=True)

            result = run_final_frame_qa(candidate, self.SCENES, temp_dir / "qa")
            payload = json.loads(result.manifest_path.read_text(encoding="utf-8"))

            self.assertEqual(len(result.frame_paths), 6)
            self.assertTrue(all(path.is_file() and path.stat().st_size > 0 for path in result.frame_paths.values()))
            self.assertTrue(all("frames_with_douyin_playback_ui" in str(path) for path in result.frame_paths.values()))
            self.assertIsNotNone(result.contact_sheet_path)
            self.assertTrue(result.contact_sheet_path.is_file())
            self.assertEqual(payload["contact_sheet"]["status"], "created")
            self.assertEqual(payload["release_status"], "review_required")


if __name__ == "__main__":
    unittest.main(verbosity=2)
