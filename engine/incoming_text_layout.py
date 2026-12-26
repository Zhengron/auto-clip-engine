"""Measured balanced wrapping; never leave an avoidable one-character last line."""
import itertools
import re
from functools import lru_cache
from pathlib import Path
import sys


@lru_cache(maxsize=1)
def tokenizer():
    vendor = Path(__file__).parent / 'vendor' / 'semantic'
    if vendor.is_dir() and str(vendor) not in sys.path:
        sys.path.insert(0, str(vendor))
    import jieba
    jieba.setLogLevel(30)
    instance = jieba.Tokenizer()
    cache = Path(__file__).parent / 'temp'
    cache.mkdir(exist_ok=True)
    instance.tmp_dir = str(cache)
    return instance


def wrap_text(text, draw, font, width, max_lines):
    units = []
    for chunk in re.findall(r'[A-Za-z0-9]+(?:[./%+_-][A-Za-z0-9]*)*|[\u4e00-\u9fff]+|[^\s]', text):
        if re.fullmatch(r'[\u4e00-\u9fff]+', chunk):
            for word in tokenizer().cut(chunk):
                units.extend(list(word) if draw.textlength(word, font=font) > width else [word])
        else:
            units.append(chunk)
    if not units:
        raise ValueError('不能排版空文案')

    @lru_cache(maxsize=None)
    def measure(start, end):
        return draw.textlength(''.join(units[start:end]), font=font)

    for count in range(1, max_lines + 1):
        best = None
        for cuts in itertools.combinations(range(1, len(units)), count - 1):
            boundaries = (0, *cuts, len(units))
            lines = [''.join(units[a:b]) for a, b in zip(boundaries, boundaries[1:])]
            sizes = [measure(a, b) for a, b in zip(boundaries, boundaries[1:])]
            if max(sizes) > width or any(line[0] in '，。；：！？、,.;:!?' for line in lines):
                continue
            cost = max(sizes) - min(sizes) + sum(len(line) == 1 for line in lines) * width
            if best is None or cost < best[0]:
                best = (cost, lines)
        if best is not None:
            return best[1]
    raise ValueError(f'文案超出可读布局容量: {text}')
