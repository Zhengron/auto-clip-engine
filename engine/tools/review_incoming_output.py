"""Decode real output, extract review frames, and check source/text contracts."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from douyin_ui_preview import compose_douyin_ui_preview


def review(root, *, emit=True):
    manifests = sorted(root.rglob('manifest.json'))
    if not manifests:
        raise ValueError('No completed production manifest')
    reports = []
    for path in manifests:
        manifest = json.loads(path.read_text(encoding='utf-8'))
        video = next(path.parent.glob('incoming_promo_*.mp4'))
        subprocess.run(['ffmpeg', '-v', 'error', '-i', str(video), '-f', 'null', '-'], check=True, capture_output=True)
        sheet = Image.new('RGB', (1080, 480), 'white')
        ui_sheet = Image.new('RGB', (1080, 480), 'white')
        duration = max(e['end'] for e in manifest['text_events'])
        for index, second in enumerate((duration * fraction for fraction in (.08, .36, .65, .92))):
            frame = path.parent / f'review_{index+1:02d}.jpg'
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(second), '-i', str(video), '-frames:v', '1', '-update', '1', str(frame)], check=True, capture_output=True)
            with Image.open(frame) as image:
                sheet.paste(image.resize((270, 480)), (index*270, 0))
            ui_frame = compose_douyin_ui_preview(frame, path.parent / f'review_ui_{index+1:02d}.jpg')
            with Image.open(ui_frame) as image:
                ui_sheet.paste(image.resize((270, 480)), (index*270, 0))
        sheet.save(path.parent / 'review_contact_sheet.jpg')
        ui_sheet.save(path.parent / 'review_ui_contact_sheet.jpg')
        sources = [s['source_path'] for s in manifest['storyboard']]
        texts = [e['text'] for e in manifest['text_events']]
        report = {'video': str(video), 'decode_passed': True, 'distinct_sources': len(set(sources)),
                  'shot_count': len(sources), 'no_duplicate_visible_layers': len(texts) == len(set(texts)),
                  'acceptance_passed': manifest['acceptance']['passed'],
                  'editable_draft': manifest['editable_jianying_draft'],
                  'semantic_review_required': True}
        intervals = {}
        for scene in manifest['storyboard']:
            intervals.setdefault(scene['source_path'], []).append((scene['source_in'], scene['source_in'] + scene['duration']))
        report['nonoverlapping_source_intervals'] = all(
            all(a[1] <= b[0] + .001 for a, b in zip(sorted(spans), sorted(spans)[1:])) for spans in intervals.values())
        if not report['acceptance_passed'] or not report['no_duplicate_visible_layers'] or not report['nonoverlapping_source_intervals'] or len(sources) < 3:
            raise ValueError(str(report))
        (path.parent / 'incoming_qa.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        reports.append(report)
    if emit:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
    return reports


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    review(parser.parse_args().directory)
