from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import reference_replica as replica


class SemanticCopySelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parameters = replica._load(replica.PARAMETERS_PATH)
        cls.copysets = replica._load(replica.COPYSETS_PATH)
        cls.catalog = replica._load(replica.SEMANTIC_PACKAGES_PATH)

    def test_nine_variants_per_template_use_unique_declared_copy_combinations(self):
        used: dict[str, list[tuple[str, ...]]] = {}
        for template_offset, template_id in enumerate(self.copysets["templates"]):
            fingerprints = []
            prior_atom_ids: list[tuple[str, ...]] = []
            for variant_number in range(1, 10):
                copyset = replica._resolve_semantic_copyset(
                    template_id,
                    self.copysets["templates"][template_id],
                    self.catalog,
                    12000 + template_offset * 100 + variant_number,
                    used,
                )
                semantic = copyset["semantic_manifest"]
                fingerprints.append(semantic["copy_combination_fingerprint"])
                self.assertEqual("unique_within_same_template_batch", semantic["copy_combination_policy"])
                atom_ids = tuple(semantic["copy_combination_fingerprint"].split("|"))
                if prior_atom_ids:
                    self.assertGreaterEqual(
                        sum(current != previous for current, previous in zip(atom_ids, prior_atom_ids[-1])),
                        2,
                        template_id,
                    )
                prior_atom_ids.append(atom_ids)
                replica._assert_no_duplicate_visible_copy(template_id, self.parameters["templates"][template_id], copyset)
                replica._assert_no_duplicate_visible_semantics(template_id, self.parameters["templates"][template_id], copyset)
            self.assertEqual(9, len(set(fingerprints)), template_id)

    def test_voiceover_falls_back_to_bgm_when_local_service_is_unavailable(self):
        profile = {
            "mode": "voiceover",
            "provider": "local",
            "script": "工厂内容怎么拍",
            "fallback_mode": "bgm_only",
        }
        with TemporaryDirectory() as temporary, patch.object(replica, "synthesize_speech", side_effect=RuntimeError("offline")):
            voiceover, selection = replica._resolve_voiceover("ST-05", profile, Path(temporary), 12.0)
        self.assertIsNone(voiceover)
        self.assertEqual("bgm_only", selection["mode"])
        self.assertIn("unavailable", selection["fallback_reason"])

    def test_voiceover_falls_back_to_bgm_when_it_cannot_fit(self):
        profile = {
            "mode": "voiceover",
            "provider": "local",
            "script": "工厂内容怎么拍",
            "max_time_fit_speed": 1.05,
            "fallback_mode": "bgm_only",
        }
        synthesis = {"duration": 20.0, "path": "voiceover.wav"}
        with TemporaryDirectory() as temporary, patch.object(replica, "synthesize_speech", return_value=synthesis):
            voiceover, selection = replica._resolve_voiceover("ST-05", profile, Path(temporary), 12.0)
        self.assertIsNone(voiceover)
        self.assertEqual("bgm_only", selection["mode"])
        self.assertIn("exceeds", selection["fallback_reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
