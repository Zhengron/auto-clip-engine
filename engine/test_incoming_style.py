import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from incoming_style import select_style
from incoming_timeline import copy_events, plan_shots
from incoming_timeline import render_events


class AdaptiveProductionTests(unittest.TestCase):
    def test_measured_background_selects_traceable_palette(self):
        for light, texture, expected in [(40, 20, 'dark_contrast'), (160, 800, 'clear_explanation'), (160, 40, 'benefit_band')]:
            style = select_style([SimpleNamespace(metrics={'frame': {'mean_luminance': light, 'laplacian_variance': texture}})])
            self.assertEqual(style['id'], expected)
            self.assertTrue(style['source_palette'].startswith('P-'))
            self.assertFalse(style['evidence']['fallback'])
        self.assertTrue(select_style([])['evidence']['fallback'])

    def test_copy_length_and_information_count_drive_duration(self):
        brief = {'headline': '按图加工', 'support': '多种规格', 'proof': '', 'cta': '', 'messages': ['多种规格']}
        short = copy_events(brief)
        long = copy_events({**brief, 'messages': ['根据图纸进行加工生产', '提供安装调试指导服务', '多种规格满足不同加工需求', '适用于不同生产场景']})
        self.assertGreater(long[0]['end'], short[0]['end'])
        self.assertEqual(len(long), 5)
        self.assertTrue(all(a['end'] <= b['start'] for a, b in zip(long[1:], long[2:])))
        with self.assertRaises(ValueError):
            copy_events({**brief, 'messages': ['长句'*100]})

    def test_longer_video_is_not_forced_to_four_shots(self):
        assets = [SimpleNamespace(metrics={'probe': {'duration_seconds': 15}, 'intake': {'source_path': str(i)}}) for i in range(12)]
        plan = plan_shots(assets, 5, 25)
        self.assertGreaterEqual(len(plan.scenes), 5)
        self.assertAlmostEqual(plan.duration, 25)
        self.assertAlmostEqual(plan.scenes[-1]['end'], 25)

    def test_profiles_reach_actual_renderer(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / 'temp') as temporary:
            for luminance, texture in [(40, 20), (150, 900), (150, 20)]:
                style = select_style([SimpleNamespace(metrics={'frame': {'mean_luminance': luminance, 'laplacian_variance': texture}})])
                events = [{'text': '按图加工', 'role': 'primary', 'start': 0, 'end': 10}, {'text': '支持多种规格', 'role': 'supporting', 'start': 2, 'end': 8}]
                overlays, geometry = render_events(events, Path(temporary), style)
                self.assertTrue(all(p.exists() for p, _, _ in overlays))
                self.assertEqual(geometry[0]['font_size'], style['primary_size'])

    def test_acceptance_uses_actual_plan_duration(self):
        from acceptance_gate import run_acceptance
        for actual, passed in [(22, True), (12, False)]:
            result = run_acceptance(actual_duration=actual, profile={'acceptance': {'target_duration': 22}})
            self.assertEqual(result.passed, passed)

    def test_real_render_does_not_call_legacy_client_planning(self):
        from incoming import run_incoming
        from test_material_intake import make_clip
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / 'temp') as temporary:
            root = Path(temporary)
            materials = root / 'videos'
            materials.mkdir()
            for index, color in enumerate(('0x4060C0', '0x40A060', '0xC0B040', '0x8040A0', '0x806050')):
                make_clip(materials, f'{index}.mp4', duration=6, color=color)
            copy = root / 'manufacturing.txt'
            copy.write_text('标题：按图加工\n卖点：支持多种规格\n提供安装指导', encoding='utf-8')
            client = SimpleNamespace(copy=lambda records: records,
                video=lambda path, duration: {'description': '测试色块', 'tags': [], 'confidence': 1},
                align=lambda events, assets: {})
            with patch('production.load_profile', side_effect=AssertionError('legacy profile called')), patch('production.build_storyboard', side_effect=AssertionError('legacy planner called')), patch('production.select_style_recipes', side_effect=AssertionError('legacy styles called')), patch('incoming_understanding.UnderstandingClient.configured', return_value=client):
                results = run_incoming(materials, copy, root / 'output', seed=1)
            self.assertTrue(results[0].acceptance.passed)
            self.assertGreater(results[0].video.stat().st_size, 1000)


if __name__ == '__main__':
    unittest.main()
