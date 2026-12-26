"""Independent source-video cuts and persistent copy events for incoming jobs."""
from __future__ import annotations

import random
import re
from pathlib import Path


def plan_shots(assets, seed: int, duration: float = 12, **kwargs):
    from incoming_shots import plan
    return plan(assets, seed, duration, **kwargs)


def copy_events(package):
    messages = package.get('messages', [package['support'], package['proof']])
    messages = [m for m in messages if m]
    estimates = [max(2.5, len(m) / 4.5) for m in messages]
    lead = max(1.5, len(package['headline']) / 8)
    tail = max(2.5, len(package['cta']) / 4.5) if package['cta'] else 0
    duration = round(max(10, lead + sum(estimates) + tail), 2)
    if duration > 30:
        raise ValueError('文案阅读时间超过 30 秒，请减少本条信息点')
    events = [dict(text=package['headline'], role='primary', start=0, end=duration)]
    cursor = lead
    paired = package.get('support_mode') == 'paired' and len(messages) == 2
    for index, (message, seconds) in enumerate(zip(messages, estimates)):
        if paired:
            events.append(dict(text=message, role='supporting', start=round(lead, 2),
                               end=round(duration - tail, 2), slot_y=785 + 170 * index))
        else:
            events.append(dict(text=message, role='supporting', start=round(cursor, 2), end=round(cursor + seconds, 2)))
            cursor += seconds
    if package['cta']:
        events.append(dict(text=package['cta'], role='action', start=round(duration-tail, 2), end=duration))
    return events


def render_events(events, directory: Path, style):
    from PIL import Image, ImageDraw, ImageFont
    overlays = []
    geometry = []
    profile = style if isinstance(style, dict) else {}
    specs = {"primary": (profile.get('primary_size', 78), 245), "supporting": (profile.get('body_size', 62), 785), "action": (profile.get('action_size', 48), 1160)}
    for index, event in enumerate(events):
        canvas = Image.new("RGBA", (1080, 1920))
        draw = ImageDraw.Draw(canvas)
        size, y = specs[event["role"]]
        y = event.get('slot_y', y)
        font_file = profile.get('font', 'font_hei.ttf')
        font = ImageFont.truetype(str(Path(__file__).parent / font_file), size)
        from incoming_text_layout import wrap_text
        lines = wrap_text(event['text'], draw, font, 730, 3 if event['role'] == 'primary' else 2)
        for row, line in enumerate(lines):
            anchor = (540, y + row * (size + round(size * profile.get('line_gap_ratio', .28))))
            box = draw.textbbox(anchor, line, font=font, anchor="mt", stroke_width=4)
            band = profile.get('band', '#FFE000' if style == 'yellow_bold' else None)
            if event["role"] == "primary" and band:
                draw.rounded_rectangle((box[0]-16, box[1]-12, box[2]+16, box[3]+12), radius=6, fill=band)
                draw.text(anchor, line, font=font, anchor="mt", fill=profile.get('primary_fill', '#161616'), stroke_width=1)
            else:
                primary = event['role'] == 'primary'
                draw.text(anchor, line, font=font, anchor="mt", fill=profile.get('primary_fill' if primary else 'body_fill', '#FFFFFF'),
                          stroke_width=4, stroke_fill=profile.get('primary_stroke' if primary else 'body_stroke', '#BA1527' if primary else '#151515'))
        box = canvas.getchannel("A").getbbox()
        if box is None or box[0] < 115 or box[1] < 180 or box[2] > 970 or box[3] > 1320:
            raise ValueError(f"文案超出播放安全区: {event['text']}")
        path = directory / f"text_event_{index:02d}.png"
        canvas.save(path)
        overlays.append((path, event["start"], event["end"]))
        geometry.append({**event, "bbox": list(box), "font_size": size, "font_file": font_file, 'lines': lines})
    return overlays, geometry
