"""Source-grounded selection; different sentence order is not a new creative."""
from __future__ import annotations

import hashlib
import itertools
import random
import re
from difflib import SequenceMatcher


def normalized(text):
    return re.sub(r"[\W_]+", "", text).casefold()


def similarity(left, right):
    a, b = normalized(left), normalized(right)
    if not a or not b:
        return 0.0
    if min(len(a), len(b)) >= 4 and (a in b or b in a):
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def fact_groups(records):
    groups = []
    result = {}
    for record in records:
        match = next((g for g in groups if any(
            (record['role'] == 'product') == (other['role'] == 'product') and (
                record.get('fact_id') and record.get('fact_id') == other.get('fact_id')
                or similarity(record['text'], other['text']) >= .82) for other in g)), None)
        if match is None:
            match = []
            groups.append(match)
        match.append(record)
        result[record['id']] = groups.index(match)
    return result


def compose_packages(records, count, seed, history=None):
    rng = random.Random(seed)
    facts = fact_groups(records)
    fact_texts = {group: min(normalized(r['text']) for r in records if facts[r['id']] == group) for group in set(facts.values())}
    products = [r for r in records if r['role'] == 'product']
    body = [r for r in records if r['role'] == 'support']
    heads = [r for r in records if r['role'] == 'headline'] or body
    actions = [r for r in records if r['role'] == 'cta']
    candidates = {}
    # Bound search before material decoding; large source libraries cannot explode combinatorially.
    for head in heads:
        choices = [r for r in body if facts[r['id']] != facts[head['id']]]
        rng.shuffle(choices)
        choices.sort(key=lambda r: (r.get('theme') != head.get('theme'),))
        for width in range(1, min(3, len(choices)) + 1):
            for selected in itertools.islice(itertools.combinations(choices, width), 500):
                used_groups = [facts[r['id']] for r in [head, *selected]]
                if len(set(used_groups)) != len(used_groups):
                    continue
                themes = {r.get('theme') for r in [head, *selected]} - {None, '', 'general'}
                if len(themes) > 1:
                    continue
                compatible = [a for a in actions if facts[a['id']] not in used_groups]
                action = rng.choice(compatible) if compatible else None
                identity = '\n'.join(sorted(fact_texts[g] for g in used_groups))
                if identity in candidates:
                    continue
                used = [head, *selected, *([action] if action else [])]
                reading_time = max(1.5, len(head['text']) / 8) + sum(max(2.5, len(r['text']) / 4.5) for r in selected)
                reading_time += max(2.5, len(action['text']) / 4.5) if action else 0
                if reading_time > 30:
                    continue
                candidates[identity] = {
                    'hook': '', 'headline': head['text'], 'support': selected[0]['text'],
                    'proof': selected[1]['text'] if len(selected) > 1 else '',
                    'cta': action['text'] if action else '', 'messages': [r['text'] for r in selected],
                    'source_atoms': used, 'product': products[0]['text'] if products else '',
                    'theme': head.get('theme', 'general'),
                    'support_mode': 'paired' if len(selected) == 2 and all(len(r['text']) <= 16 for r in selected) else 'sequence',
                    'information_fingerprint': hashlib.sha256(identity.encode()).hexdigest(),
                    'fact_groups': sorted(used_groups),
                }
                if len(candidates) >= 2000:
                    break
            if len(candidates) >= 2000:
                break
        if len(candidates) >= 2000:
            break
    if len(candidates) < count:
        raise ValueError(f"文案仅能组成 {len(candidates)} 套不同信息组合，申请 {count} 条；请减少数量或补充不同卖点。换顺序不计新方案。")
    remaining = list(candidates.values())
    rng.shuffle(remaining)
    output, used_counts = [], {}
    while len(output) < count:
        # Prefer information-rich creatives, then least-used facts rather than independent random slots.
        best = max(remaining, key=lambda p: (
            -(history or {}).get(p['information_fingerprint'], 0),
            len(p['messages']) >= 2,
            sum(1 / (1 + used_counts.get(g, 0)) for g in p['fact_groups']) / len(p['fact_groups']) + .04 * len(p['messages'])))
        remaining.remove(best)
        best['id'] = f'incoming_{len(output) + 1:02d}'
        best['previous_uses'] = (history or {}).get(best['information_fingerprint'], 0)
        output.append(best)
        for group in best['fact_groups']:
            used_counts[group] = used_counts.get(group, 0) + 1
    return output
