"""Regression checks for material_semantics (素材语义层)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from material_intake import DECISION_APPROVE, DECISION_REVIEW, ScreenResult
from material_semantics import (
    apply_semantics,
    classify_message_by_rules,
    enrich_pipeline,
    speech_segments,
    transcribe_openai,
)


class SpeechSegmentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="semantics_test_")
        self.dir = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _clip(self, name: str, *, with_audio: bool = True) -> Path:
        from test_material_intake import make_clip

        return make_clip(self.dir, name, duration=3.0, with_audio=with_audio)

    def test_speech_segments_sine_audio_speaks(self) -> None:
        clip = self._clip("speech.mp4", with_audio=True)
        speech = speech_segments(clip)
        self.assertGreater(speech["speaking_ratio"], 0.3)
        self.assertGreater(speech["duration_seconds"], 2.0)

    def test_speech_segments_muted_silent(self) -> None:
        clip = self._clip("muted.mp4", with_audio=False)
        speech = speech_segments(clip)
        self.assertLessEqual(speech["speaking_ratio"], 0.3)


class TranscriptClientTests(unittest.TestCase):
    def test_transcribe_without_endpoint_returns_none(self) -> None:
        self.assertIsNone(transcribe_openai("unused.mp4"))

    def test_transcribe_http_error_returns_none(self) -> None:
        with patch("material_semantics._requests") as requests_mock:
            requests_mock.post.side_effect = RuntimeError("offline")
            self.assertIsNone(transcribe_openai("x.mp4", endpoint="http://127.0.0.1:9886/v1"))


class RuleClassificationTests(unittest.TestCase):
    def test_empty_text_is_irrelevant(self) -> None:
        result = classify_message_by_rules("")
        self.assertTrue(result["irrelevant"])
        self.assertEqual(result["roles"], ["irrelevant"])

    def test_hook_detection(self) -> None:
        result = classify_message_by_rules("工厂老板怕短视频投了没效果，担心成本预算")
        self.assertFalse(result["irrelevant"])
        self.assertIn("hook", result["roles"])
        self.assertGreaterEqual(result["confidence"], 0.3)

    def test_proof_detection(self) -> None:
        result = classify_message_by_rules("我们服务客户超过千家，覆盖山西所有地市，成立超十年")
        self.assertIn("proof", result["roles"])

    def test_cta_detection(self) -> None:
        result = classify_message_by_rules("想了解方案，后台咨询我，约见面看案例")
        self.assertIn("cta", result["roles"])


class SemanticMergeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="semantics_merge_")
        self.dir = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_talking_speaking_boosts_priority(self) -> None:
        base = ScreenResult("a", DECISION_REVIEW, 50.0, 0.70, [], {"probe": {}}, talking_head=True)
        speech = {"speaking_ratio": 0.85, "duration_seconds": 12.0}
        classification = {"roles": ["advantage"], "top_role": "advantage", "irrelevant": False}
        merged = apply_semantics(base, transcript="我们是专业团队全包服务", speech=speech, classification=classification)
        self.assertGreater(merged.priority_score, base.priority_score)
        self.assertIn("talking_head_priority", merged.semantic_tags)
        self.assertEqual(merged.decision, DECISION_APPROVE)  # 质量0.70≥0.62 且出镜说话 → 提升

    def test_low_quality_talking_head_not_promoted(self) -> None:
        base = ScreenResult("a", DECISION_REVIEW, 40.0, 0.50, [], {}, talking_head=True)
        speech = {"speaking_ratio": 0.9, "duration_seconds": 12.0}
        merged = apply_semantics(base, transcript="随便说两句", speech=speech)
        self.assertEqual(merged.decision, DECISION_REVIEW)

    def test_irrelevant_speech_no_boost(self) -> None:
        base = ScreenResult("a", DECISION_REVIEW, 40.0, 0.70, [], {}, talking_head=True)
        speech = {"speaking_ratio": 0.5, "duration_seconds": 12.0}
        classification = {"roles": ["irrelevant"], "irrelevant": True}
        merged = apply_semantics(base, speech=speech, classification=classification)
        self.assertNotIn("talking_head_priority", merged.semantic_tags)

    def test_enrich_pipeline_end_to_end(self) -> None:
        from test_material_intake import make_clip

        clip = make_clip(self.dir, "enrich.mp4", duration=3.0, with_audio=True)
        base = ScreenResult("enrich", DECISION_REVIEW, 45.0, 0.68, [], {}, talking_head=True)
        with patch("material_semantics.transcribe_openai", return_value="我们是专业团队，全包服务，客户超过千家"):
            enriched = enrich_pipeline(base, clip)
        self.assertIn("talking_head_priority", enriched.semantic_tags)
        self.assertGreater(enriched.priority_score, base.priority_score)
        self.assertIn("transcribed", enriched.semantic_tags)


class SemanticEdgeTests(unittest.TestCase):
    """覆盖 material_semantics 的异常/兜底分支（目标 ≥90%）。"""
    def test_transcribe_bad_endpoint_fails_gracefully(self) -> None:
        import json
        from unittest.mock import MagicMock
        from material_semantics import _requests, transcribe_openai

        if _requests is None:
            self.skipTest("requests 不可用")
        mock_response = MagicMock()
        mock_response.raise_for_status.side_effect = RuntimeError("http down")
        with unittest.mock.patch("material_semantics._requests") as requests_mock:
            requests_mock.post.return_value = mock_response
            result = transcribe_openai("x.mp4", endpoint="http://127.0.0.1:9886/v1")
        self.assertIsNone(result)

    def test_transcribe_success_path(self) -> None:
        from unittest.mock import MagicMock
        from material_semantics import transcribe_openai

        with tempfile.TemporaryDirectory() as directory:
            probe = Path(directory) / "probe.mp4"
            probe.write_bytes(b"fake-video-bytes")
            mock_response = MagicMock()
            mock_response.raise_for_status.return_value = None
            mock_response.json.return_value = {"text": "工厂老板怕短视频投了没效果"}
            with unittest.mock.patch("material_semantics._requests") as requests_mock:
                requests_mock.post.return_value = mock_response
                text = transcribe_openai(probe, endpoint="http://127.0.0.1:9886/v1")
        self.assertEqual(text, "工厂老板怕短视频投了没效果")

    def test_transcribe_empty_text_returns_none(self) -> None:
        from unittest.mock import MagicMock
        from material_semantics import transcribe_openai

        with tempfile.TemporaryDirectory() as directory:
            probe = Path(directory) / "probe.mp4"
            probe.write_bytes(b"fake")
            for payload in ({"text": ""}, [1, 2, 3]):
                mock_response = MagicMock()
                mock_response.raise_for_status.return_value = None
                mock_response.json.return_value = payload
                with unittest.mock.patch("material_semantics._requests") as requests_mock:
                    requests_mock.post.return_value = mock_response
                    text = transcribe_openai(probe, endpoint="http://127.0.0.1:9886/v1")
                self.assertIsNone(text)

    def test_transcribe_requests_unavailable_returns_none(self) -> None:
        # 无 requests 库时（真实环境）transcribe 直接返回 None（覆盖 _requests is None 分支）
        from material_semantics import _requests, transcribe_openai

        if _requests is not None:
            self.skipTest("requests 可用，跳过无依赖分支")
        with tempfile.TemporaryDirectory() as directory:
            probe = Path(directory) / "probe.mp4"
            probe.write_bytes(b"fake")
            self.assertIsNone(transcribe_openai(probe, endpoint="http://127.0.0.1:9886/v1"))

    def test_apply_semantics_speaking_thresholds(self) -> None:
        from material_semantics import apply_semantics

        base = ScreenResult("a", DECISION_REVIEW, 40.0, 0.7, [], {}, talking_head=False)
        low = apply_semantics(base, speech={"speaking_ratio": 0.1, "duration_seconds": 12.0})
        self.assertNotIn("speaking", low.semantic_tags)
        mid = apply_semantics(base, speech={"speaking_ratio": 0.5, "duration_seconds": 12.0})
        self.assertIn("speaking", mid.semantic_tags)
        self.assertNotIn("heavy_speaking", mid.semantic_tags)
        high = apply_semantics(base, speech={"speaking_ratio": 0.8, "duration_seconds": 12.0})
        self.assertIn("heavy_speaking", high.semantic_tags)

    def test_classify_message_mixed_roles(self) -> None:
        from material_semantics import classify_message_by_rules

        result = classify_message_by_rules("我们是专业团队，服务超过千家客户，想了解方案可以咨询")
        self.assertFalse(result["irrelevant"])
        self.assertIn("advantage", result["roles"])
        self.assertIn("cta", result["roles"])

    def test_enrich_without_speech_info(self) -> None:
        from material_semantics import apply_semantics

        base = ScreenResult("a", DECISION_REVIEW, 40.0, 0.7, [], {}, talking_head=False)
        merged = apply_semantics(base, transcript="有内容")
        self.assertIn("transcribed", merged.semantic_tags)
        self.assertEqual(merged.priority_score, 40.0)  # 无说话/分类 → 无加成

    def test_enrich_pipeline_no_sidecar(self) -> None:
        from test_material_intake import make_clip
        from material_semantics import enrich_pipeline

        with tempfile.TemporaryDirectory() as directory:
            clip = make_clip(Path(directory), "e.mp4", duration=3.0, with_audio=True)
            base = ScreenResult("e", DECISION_REVIEW, 45.0, 0.68, [], {}, talking_head=False)
            with unittest.mock.patch("material_semantics.transcribe_openai", return_value=None):
                enriched = enrich_pipeline(base, clip)
        self.assertIn("speaking", enriched.semantic_tags)


if __name__ == "__main__":
    unittest.main(verbosity=2)
