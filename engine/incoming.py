"""Run raw video + supplied copy directly into reviewable promotional MP4s."""
from __future__ import annotations

import argparse
import json
import secrets
from pathlib import Path

from incoming_copy import build_incoming_copy, incoming_profile, read_copy_sources


def run_incoming(materials: Path, copy: Path, output: Path, *, count: int = 1, music: Path | None = None, seed: int | None = None, history_dir: Path | None = None):
    if not materials.is_dir():
        raise ValueError(f"视频素材目录不存在: {materials}")
    if music is not None and not music.is_dir():
        raise ValueError(f"音乐目录不存在: {music}")
    if music is None:
        settings = json.loads((Path(__file__).parent / 'templates/incoming_defaults.json').read_text(encoding='utf-8'))
        library = (Path(__file__).parent / settings['music_library']).resolve()
        music = library if library.is_dir() else None
    actual_seed = seed if seed is not None else secrets.randbits(32)
    from incoming_understanding import UnderstandingClient
    understanding = UnderstandingClient.configured()
    records = read_copy_sources(copy)
    if understanding:
        records = understanding.copy(records)
    from incoming_history import UsageHistory
    history = UsageHistory(history_dir, materials, records) if history_dir is not None else None
    previous = history.load() if history else {'copy': {}, 'material': {}}
    copy_result = build_incoming_copy(records, count, actual_seed, previous['copy'])
    copy_result['understanding'] = 'model_grounded_extraction' if understanding else 'source_selection_only'
    profile = incoming_profile(copy_result, music)
    from production import run_production
    results = run_production("incoming", materials, [], output_dir=output, count=count, seed=actual_seed,
                             profile_override=profile, copy_override=copy_result, understanding_client=understanding,
                             incoming_material_usage=previous['material'])
    for result in results:
        root = result.manifest.parent
        (root / "copy_library.json").write_text(json.dumps(copy_result, ensure_ascii=False, indent=2), encoding="utf-8")
        review = ["# 本批来料文案审核", "", f"批次随机种子：{actual_seed}", "", "所有句子来自输入文案，未生成产品事实。", ""]
        review.extend(f"- {a['text']}（来源：{a['source']}，段落/行 {a['line']}）" for a in copy_result["atoms"])
        review.extend(['', '## 组合与能力边界', '', f"理解模式：{copy_result['understanding']}"])
        for package in copy_result['packages']:
            review.extend(['', f"### {package['id']}", f"- 主张：{package['headline']}",
                           *[f"- 支持信息：{text}" for text in package['messages']],
                           f"- 转化：{package['cta'] or '未提供，不补造'}",
                           f"- 信息指纹：{package['information_fingerprint']}"])
            review.append(f"- 历史使用：{package['previous_uses']} 次（候选池有限时优先少用，不伪造无限新文案）")
        (root / "copy_review.md").write_text("\n".join(review), encoding="utf-8")
        from tools.review_incoming_output import review as review_output
        review_output(root, emit=False)
    if history and results and all(r.acceptance.passed for r in results):
        history.record(copy_result['packages'], results)
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description="来料加工：原始视频 + 文案文件/目录 → MP4")
    parser.add_argument("--materials", type=Path, required=True)
    parser.add_argument("--copy", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--music", type=Path)
    parser.add_argument('--history-dir', type=Path)
    args = parser.parse_args(argv)
    try:
        results = run_incoming(args.materials, args.copy, args.output, count=args.count, music=args.music, history_dir=args.history_dir)
    except (ValueError, OSError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps([r.to_mapping() for r in results], ensure_ascii=False, indent=2))
    return 0 if all(r.acceptance.passed for r in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
