from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from grade_materials import grade_batch, list_videos


class GradeMaterialsTests(unittest.TestCase):
    def test_list_and_grade_one_if_pool_exists(self):
        pool = Path(__file__).resolve().parent / "processed"
        videos = list_videos(pool)
        if len(videos) < 1:
            self.skipTest("no processed videos in workspace")
        with TemporaryDirectory() as temporary:
            manifest = grade_batch(pool, Path(temporary), count=1, seed=1)
            self.assertEqual(1, manifest["count_graded"])
            graded = Path(manifest["items"][0]["graded_video"])
            self.assertTrue(graded.is_file())
            self.assertTrue(Path(manifest["items"][0]["compare"]).is_file())
            self.assertTrue((Path(temporary) / "grade_manifest.json").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
