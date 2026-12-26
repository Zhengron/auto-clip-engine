import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from incoming_copy import read_copy_sources, build_incoming_copy
from incoming_planner import similarity, compose_packages, fact_groups
from incoming_shots import plan, match_evidence
from incoming_understanding import UnderstandingClient
from incoming_history import UsageHistory
from incoming_text_layout import wrap_text


def rows():
    return [{'id': str(i), 'text': text, 'role': role, 'source': 'supplied.txt', 'line': i + 1}
            for i, (role, text) in enumerate([('headline', '按需定制设备'), ('support', '提供安装指导'),
                                             ('support', '适配不同工况'), ('support', '支持多种规格'),
                                             ('cta', '联系咨询'), ('product', '设备')])]


def asset(index, duration=15, description=''):
    return SimpleNamespace(asset_id=str(index), priority_score=90, semantic_tags=[],
        metrics={'probe': {'duration_seconds': duration}, 'intake': {'source_path': f'{index}.mp4'},
                 'understanding': {'description': description, 'tags': [], 'confidence': .9}})


class PlannerTests(unittest.TestCase):
    def test_bounded_search_and_reading_budget(self):
        import hashlib
        large = [{'id': str(i), 'role': 'headline' if i < 4 else 'support',
                  'text': hashlib.sha256(str(i).encode()).hexdigest()[:12]} for i in range(60)]
        with patch('incoming_planner.fact_groups', return_value={r['id']: i for i, r in enumerate(large)}):
            self.assertEqual(len(compose_packages(large, 1, 0)), 1)
        long = [{'id': str(i), 'role': role, 'text': char * 42} for i, (role, char) in enumerate(
            [('headline', 'a'), ('support', 'b'), ('support', 'c'), ('support', 'd'), ('cta', 'e')])]
        self.assertEqual(len(compose_packages(long, 1, 0)[0]['messages']), 1)

    def test_balanced_wrap_and_preserved_numbers(self):
        draw = SimpleNamespace(textlength=lambda text, font: len(text) * 10)
        lines = wrap_text('按企业情况定制内容', draw, None, 80, 3)
        self.assertTrue(all(len(line) > 1 for line in lines))
        self.assertEqual(''.join(lines), '按企业情况定制内容')
        self.assertTrue(any('情况' in line for line in lines))
        self.assertIn('100+', ''.join(wrap_text('覆盖100+行业', draw, None, 60, 3)))
        with self.assertRaises(ValueError):
            wrap_text('', draw, None, 80, 3)
        with self.assertRaises(ValueError):
            wrap_text('long_unbreakable_value', draw, None, 20, 2)
        self.assertTrue(wrap_text('一句话，另句话', draw, None, 40, 3))

    def test_history_isolated_and_prioritizes_unused(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / 'temp') as temporary:
            root = Path(temporary)
            history = UsageHistory(root, root, rows())
            self.assertEqual(history.load(), {'copy': {}, 'material': {}})
            packages = compose_packages(rows(), 1, 0)
            manifest = root / 'manifest.json'
            manifest.write_text(json.dumps({'storyboard': [{'source_path': 'one.mp4'}]}), encoding='utf-8')
            history.record(packages, [SimpleNamespace(manifest=manifest)])
            previous = history.load()
            self.assertEqual(previous['material'], {'one.mp4': 1})
            new = compose_packages(rows(), 1, 0, previous['copy'])
            self.assertNotEqual(new[0]['information_fingerprint'], packages[0]['information_fingerprint'])
            other = UsageHistory(root, root / 'another-customer', rows())
            self.assertEqual(other.load()['copy'], {})

    def test_nine_is_not_nine_duplicates(self):
        result = compose_packages(rows(), 7, 2)
        self.assertEqual(len({p['information_fingerprint'] for p in result}), 7)
        self.assertEqual(result, compose_packages(rows(), 7, 2))
        with self.assertRaisesRegex(ValueError, '仅能组成 7'):
            compose_packages(rows(), 8, 2)
        for package in result:
            self.assertEqual(len(package['fact_groups']), len(set(package['fact_groups'])))
            self.assertTrue(set([package['headline'], *package['messages']]) <= {r['text'] for r in rows()})

    def test_similar_facts_and_theme_boundaries(self):
        self.assertEqual(similarity('', 'a'), 0)
        self.assertEqual(similarity('安装指导', '提供安装指导'), 1)
        records = rows()
        records[1]['fact_id'] = records[2]['fact_id'] = 'same'
        self.assertEqual(fact_groups(records)['1'], fact_groups(records)['2'])
        records[0]['theme'] = 'a'
        records[3]['theme'] = 'b'
        result = compose_packages(records, 1, 0)
        self.assertNotIn(records[3]['text'], result[0]['messages'])
        unlabelled = [{**r, 'role': 'support'} for r in rows()[:3]]
        self.assertTrue(compose_packages(unlabelled, 1, 0))
        duplicate = [rows()[0], {**rows()[0], 'id': 'duplicate', 'role': 'support'}]
        with self.assertRaises(ValueError):
            compose_packages(duplicate, 1, 0)
        product_first = [rows()[-1], *rows()[:-1]]
        self.assertTrue(compose_packages(product_first, 1, 0))

    def test_long_file_nonoverlapping_and_usage(self):
        from acceptance_gate import check_source_intervals
        self.assertEqual(check_source_intervals([('a.mp4', 0, 3), ('a.mp4', 3, 3)]), [])
        self.assertTrue(check_source_intervals([('a.mp4', 0, 3), ('a.mp4', 2, 3)]))
        self.assertTrue(check_source_intervals([('a.mp4', -1, 3)]))
        result = plan([asset(0, 30)], 3, 12)
        intervals = sorted((s['trim_start_seconds'], s['trim_start_seconds'] + s['duration']) for s in result.scenes)
        self.assertTrue(all(a[1] <= b[0] + .00001 for a, b in zip(intervals, intervals[1:])))
        usage = {}
        pool = [asset(i) for i in range(10)]
        first = plan(pool, 0, 12, usage=usage)
        second = plan(pool, 0, 12, usage=usage)
        self.assertNotEqual([s['source_path'] for s in first.scenes], [s['source_path'] for s in second.scenes])
        for duration in (0, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                plan(pool, 0, duration)
        with self.assertRaises(ValueError):
            plan([asset(0, 1)], 0, 12)

    def test_matching_evidence(self):
        pool = [asset(0, description='安装设备指导'), asset(1, description='包装外观'), asset(2)]
        events = [{'text': '安装设备指导', 'role': 'supporting', 'start': 0, 'end': 12}]
        result = plan(pool, 0, 12, events=events)
        self.assertEqual(result.scenes[0]['source_path'], '0.mp4')
        self.assertGreater(result.scenes[0]['asset_match']['score'], 0)
        result = plan(pool, 0, 12, events=events, alignment={0: {'1': 1}})
        self.assertEqual(result.scenes[0]['source_path'], '1.mp4')
        self.assertTrue(match_evidence(pool[2], '无内容')[1]['source'].endswith('only'))
        pool[2].semantic_tags = ['安装设备']
        self.assertEqual(match_evidence(pool[2], '安装设备')[1]['source'], 'existing_tags')

    def test_parse_roles_units_and_corrupt_docx(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent / 'temp') as temporary:
            file = Path(temporary) / 'copy.txt'
            file.write_text('标题：设备\n速度为10m/s\n转化：联系咨询', encoding='utf-8')
            parsed = read_copy_sources(file)
            self.assertEqual(parsed[1]['role'], 'support')
            self.assertEqual(parsed[1]['text'], '速度为10m/s')
            broken = file.with_suffix('.docx')
            broken.write_bytes(b'not docx')
            with self.assertRaisesRegex(ValueError, 'DOCX'):
                read_copy_sources(broken)


class UnderstandingTests(unittest.TestCase):
    def setUp(self):
        self.client = UnderstandingClient('http://localhost/v1', 'test', 'secret', timeout=.1)

    def test_transport_and_failure_no_fallback(self):
        response = {'choices': [{'message': {'content': '{"ok":true}'}}]}
        with patch('urllib.request.urlopen', return_value=io.BytesIO(json.dumps(response).encode())) as transport:
            self.assertTrue(self.client.ask('instruction', 'data')['ok'])
            self.assertEqual(transport.call_args.args[0].get_header('Authorization'), 'Bearer secret')
        for data in [b'invalid', b'{}', json.dumps({'choices': [{'message': {'content': '[]'}}]}).encode(), b'x'*(4*1024*1024+1)]:
            with patch('urllib.request.urlopen', return_value=io.BytesIO(data)), self.assertRaises(ValueError):
                self.client.ask('instruction', 'data')
        for error in (TimeoutError(), urllib.error.URLError('offline')):
            with patch('urllib.request.urlopen', side_effect=error), self.assertRaisesRegex(ValueError, '未回退'):
                self.client.ask('instruction', 'data')
        with self.assertRaises(ValueError):
            UnderstandingClient('file:///bad', '')
        with patch.dict(os.environ, {'AUTOCLIP_SEMANTIC_ENDPOINT': '', 'AUTOCLIP_SEMANTIC_MODEL': ''}), patch.object(Path, 'is_file', return_value=False):
            self.assertIsNone(UnderstandingClient.configured())
        with patch.dict(os.environ, {'AUTOCLIP_SEMANTIC_ENDPOINT': 'http://local/v1', 'AUTOCLIP_SEMANTIC_MODEL': 'model'}), patch.object(Path, 'is_file', return_value=False):
            self.assertEqual(UnderstandingClient.configured().model, 'model')

    def test_grounding_validation(self):
        source = rows()[:2]
        atoms = [{'source_id': r['id'], 'text': r['text'], 'role': r['role'], 'theme': 'general', 'fact_id': r['id']} for r in source]
        with patch.object(self.client, 'ask', return_value={'atoms': atoms}):
            self.assertEqual(len(self.client.copy(source)), 2)
        bads = [[], [None], atoms[:1], [{**atoms[0], 'text': '虚构收益'}], [{**atoms[0], 'role': 'invalid'}], [{**atoms[0], 'theme': ''}]]
        for bad in bads:
            with patch.object(self.client, 'ask', return_value={'atoms': bad}), self.assertRaises(ValueError):
                self.client.copy(source)
        with patch.object(self.client, 'ask', return_value={'atoms': [{**atoms[0], 'text': '设备'}]}), self.assertRaises(ValueError):
            self.client.copy([{**source[0], 'text': '2980元设备'}])

    def test_video_and_alignment(self):
        valid = {'description': '设备展示', 'tags': ['设备'], 'confidence': .9}
        with patch('subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=b'jpeg')), patch.object(self.client, 'ask', return_value=valid):
            self.assertEqual(self.client.video('sample.mp4', 10)['sample_times'], [1.5, 5.0, 8.5])
        with patch('subprocess.run', return_value=SimpleNamespace(returncode=1)), self.assertRaises(ValueError):
            self.client.video('bad.mp4', 10)
        for invalid in [{**valid, 'description': ''}, {**valid, 'tags': [1]}, {**valid, 'confidence': True}]:
            with patch('subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=b'jpeg')), patch.object(self.client, 'ask', return_value=invalid), self.assertRaises(ValueError):
                self.client.video('bad.mp4', 10)
        good = {'event_index': 0, 'asset_id': '0', 'score': 1}
        with patch.object(self.client, 'ask', return_value={'matches': [good]}):
            self.assertEqual(self.client.align([{}], [asset(0)]), {0: {'0': 1}})
        for matches in (None, [None], [{**good, 'asset_id': 'unknown'}]):
            with patch.object(self.client, 'ask', return_value={'matches': matches}), self.assertRaises(ValueError):
                self.client.align([{}], [asset(0)])


if __name__ == '__main__':
    unittest.main()
