"""Regression checks for jianying_draft (通用剪映草稿导出)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from jianying_draft import _assert_generic_draft_contract, export_editable_draft


def _make_sources(directory: Path, count: int = 4) -> list[Path]:
    from test_material_intake import make_clip

    clips = []
    for index in range(count):
        color = ("0x4060C0", "0x40A060", "0xC0B040", "0x8040A0")[index % 4]
        clips.append(make_clip(directory, f"scene_{index}.mp4", duration=4.5, color=color))
    return clips


def _make_overlays(directory: Path, count: int = 4) -> list[Path]:
    from PIL import Image, ImageDraw

    paths = []
    for index in range(count):
        image = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        ImageDraw.Draw(image).rectangle((200, 300, 800, 500), fill=(255, 255, 255, 255))
        path = directory / f"overlay_{index}.png"
        image.save(path)
        paths.append(path)
    return paths


class JianyingDraftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp = tempfile.TemporaryDirectory(prefix="draft_test_")
        cls.dir = Path(cls.temp.name)
        cls.sources = _make_sources(cls.dir)
        cls.overlays = _make_overlays(cls.dir)
        # BGM 合成
        cls.bgm = cls.dir / "bgm.wav"
        import subprocess

        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=220:duration=12:sample_rate=24000", str(cls.bgm)],
            check=True, capture_output=True,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp.cleanup()

    def test_generic_draft_exports_with_contract(self) -> None:
        out = self.dir / "out"
        scene_clips = [(source, 0.4, 3.3 if index < 3 else 3.0) for index, source in enumerate(self.sources)]
        overlays = [(overlay, index * 3.0, index * 3.0 + 3.0) for index, overlay in enumerate(self.overlays)]
        draft = export_editable_draft(
            out,
            client_id="demo_client",
            package_id="client_package_00",
            scene_clips=scene_clips,
            overlays=overlays,
            bgm=self.bgm,
            total_duration=12.0,
            transition_duration=0.3,
            rendered_output=None,
            native_texts=[{"text": f"文案{i}", "start": i * 3.0, "end": i * 3.0 + 3.0} for i in range(4)],
        )
        self.assertTrue(draft.is_dir())
        self.assertTrue((draft / "draft_content.json").is_file())
        self.assertTrue((draft / "draft_meta_info.json").is_file())
        self.assertTrue((draft / "autoclip_editable_manifest.json").is_file())
        self.assertTrue((draft / "EDITOR_HANDOFF.md").is_file())
        self.assertTrue((draft / "media").is_dir())
        media_count = len(list((draft / "media").iterdir()))
        self.assertGreaterEqual(media_count, 4 + 4 + 1)  # 4 源 + 4 叠层 + 1 BGM
        # 结构门禁
        _assert_generic_draft_contract(draft)
        # manifest 内容
        manifest = json.loads((draft / "autoclip_editable_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["client_id"], "demo_client")
        self.assertEqual(manifest["total_duration_seconds"], 12.0)
        self.assertEqual(len(manifest["raw_scene_sources"]), 4)

    def test_draft_contract_rejects_incomplete(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            empty = Path(directory) / "empty_draft"
            empty.mkdir()
            (empty / "draft_meta_info.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError):
                _assert_generic_draft_contract(empty)


if __name__ == "__main__":
    unittest.main(verbosity=2)
