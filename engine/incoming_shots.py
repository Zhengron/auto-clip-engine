"""Plan real source intervals, with inspectable semantic evidence and usage penalties."""
from __future__ import annotations

import math
import random
import re
from pathlib import Path


def tokens(text):
    words = re.findall(r'[a-z0-9]+|[\u4e00-\u9fff]+', text.casefold())
    return {token for word in words for token in ([word] if len(word) < 3 else [word[i:i+2] for i in range(len(word)-1)])}


def match_evidence(asset, text):
    understood = asset.metrics.get('understanding', {})
    intake = asset.metrics.get('intake', {})
    description = understood.get('description', '')
    tags = understood.get('tags', []) or getattr(asset, 'semantic_tags', [])
    content = ' '.join([description, *tags])
    source = 'visual_description' if description else 'existing_tags'
    if not content:
        content = Path(intake['source_path']).stem
        source = 'filename_hint_only'
    wanted, available = tokens(text), tokens(content)
    overlap = sorted(wanted & available)
    score = len(overlap) / max(1, len(wanted))
    if source == 'filename_hint_only':
        score *= .2
    return score, {'source': source, 'matched_terms': overlap, 'description': description}


def plan(assets, seed, duration, *, events=None, usage=None, alignment=None):
    from storyboard_planner import StoryboardPlan
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('视频时长必须为有限正数')
    rng = random.Random(seed)
    usage = usage if usage is not None else {}
    feasible = []
    for count in range(max(3, int(duration / 5)), min(10, int(duration / 2.4)) + 1):
        length = duration / count
        capacity = sum(min(count, int(float(a.metrics.get('probe', {}).get('duration_seconds') or 0) / length)) for a in assets)
        if capacity >= count:
            feasible.append(count)
    if not feasible:
        raise ValueError(f'来料可用区间不足以组成 {duration:.1f} 秒视频，请补充有效片段')
    count = rng.choice(feasible)
    length = duration / count
    candidates = []
    for asset in assets:
        source_duration = float(asset.metrics['probe']['duration_seconds'])
        slots = min(count, int(source_duration / length))
        for slot in range(slots):
            window = source_duration / slots
            start = slot * window + rng.uniform(0, max(0, window - length))
            candidates.append((asset, start))
    scenes, selected_paths = [], set()
    events = events or []
    for index in range(count):
        midpoint = (index + .5) * length
        active = [(i, e) for i, e in enumerate(events) if e['start'] <= midpoint < e['end']]
        # Supporting content has the strongest relation to the current picture; persistent titles remain context.
        active.sort(key=lambda pair: pair[1]['role'] == 'supporting', reverse=True)
        target_index, target = active[0] if active else (0, {'text': ''})
        ranked = []
        for asset, start in candidates:
            path = asset.metrics['intake']['source_path']
            score, evidence = match_evidence(asset, target['text'])
            if alignment is not None:
                score = alignment.get(target_index, {}).get(getattr(asset, 'asset_id', ''), 0)
                evidence['source'] = 'model_alignment' if score else 'unmatched_model_evidence'
            priority = float(getattr(asset, 'priority_score', 0)) / 100
            utility = score * 4 + .15 * priority - .35 * usage.get(path, 0) - 1.5 * (path in selected_paths) + rng.random() * .1
            ranked.append((utility, score, evidence, asset, start))
        _, score, evidence, asset, start = max(ranked, key=lambda item: item[0])
        candidates.remove((asset, start))
        path = asset.metrics['intake']['source_path']
        selected_paths.add(path)
        usage[path] = usage.get(path, 0) + 1
        scenes.append({'scene_id': f'I{index + 1:02d}', 'start': index * length, 'end': (index + 1) * length,
                       'duration': length, 'trim_start_seconds': round(start, 6), 'source_path': path,
                       'layout': None, 'intent': 'source_material', 'phase': 'visual', 'copy_text': target['text'],
                       'asset_match': {'score': round(score, 4), 'evidence': evidence,
                                       'reasons': ['画文证据排序、技术质量及批内使用次数联合选择'],
                                       'needs_review': score <= 0 or evidence['source'] == 'filename_hint_only'}})
    return StoryboardPlan(scenes=scenes, duration=duration, total_target=duration)
