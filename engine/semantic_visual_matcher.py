"""semantic_visual_matcher.py — 语义-画面匹配器（备忘 §2.2 三大问题之二）。

链路：成片配音稿（Whisper 转写分段）→ 语义角色分类 → 素材标签匹配 → 每句素材候选排序。

与现有模块的分工：
  - material_semantics：素材侧（VAD/ASR/规则分类，口播优质优先）——素材标签来源之一。
  - asset_catalog：素材画面标签（shot_type/action/text_safe_zone）——标签来源之二。
  - 本模块：**句子侧语义** → 与素材标签做加权匹配（新增）。

词典可随客户档案覆盖（copy_semantic_dict），默认提供「设备 SKU 展示」域角色
（2026-08-05 样片口播域：产品/参数/案例/工厂实景/CTA），零客户硬编码（D1/D4）。

匹配原则：句子语义标签 ↔ 素材标签交集加权；无匹配不硬失败，按素材优先级兜底
（与 asset_catalog 的「不跨类回退」不同——这里是候选排序，不是硬选择）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

# 设备 SKU 展示域语义角色 → 关键词（样片口播域，客户档案可覆盖）
DEFAULT_SEMANTIC_DICT: dict[str, tuple[str, ...]] = {
    "product_showcase": ("设备", "产品", "型号", "机器", "这一款", "这款"),
    "spec": ("参数", "功率", "产能", "效率", "尺寸", "重量", "吨位", "转速"),
    "factory_scene": ("车间", "生产线", "厂区", "生产", "加工", "流水线", "现场"),
    "case": ("客户", "案例", "用了", "反馈", "效果", "对比", "原来"),
    "cta": ("咨询", "联系", "来电", "试机", "试", "了解", "方案", "电话"),
    "quality": ("质保", "售后", "稳定", "耐用", "品质", "服务", "保障"),
}

# 素材标签 → 语义角色 的映射权重（素材侧标签：asset_catalog.shot_type / semantic_tags）
ASSET_TAG_ROLE_WEIGHTS: dict[str, tuple[str, float]] = {
    # shot_type（画面类型）
    "product_closeup": ("product_showcase", 0.9),
    "product_full": ("product_showcase", 0.8),
    "machine_detail": ("spec", 0.7),
    "production_line": ("factory_scene", 0.9),
    "workshop": ("factory_scene", 0.85),
    "factory_exterior": ("factory_scene", 0.7),
    "customer_site": ("case", 0.8),
    "talking_head": ("case", 0.5),
    # semantic_tags（素材语义层标签）
    "speaking": ("case", 0.4),
    "message:first_sentence": ("product_showcase", 0.6),
    "message:proof": ("case", 0.7),
    "message:cta": ("cta", 0.9),
}


@dataclass(frozen=True)
class SegmentClassification:
    text: str
    roles: list[str]               # 命中的语义角色（按得分降序）
    matched: dict[str, list[str]]  # 角色 → 命中关键词
    confidence: float

    def to_mapping(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "roles": self.roles,
            "matched": self.matched,
            "confidence": round(self.confidence, 2),
        }


@dataclass(frozen=True)
class AssetMatch:
    asset_id: str
    score: float
    reasons: list[str]

    def to_mapping(self) -> dict[str, Any]:
        return {"asset_id": self.asset_id, "score": round(self.score, 3), "reasons": self.reasons}


def classify_segment(
    text: str | None,
    *,
    dictionary: Mapping[str, Sequence[str]] | None = None,
) -> SegmentClassification:
    """配音稿句子 → 语义角色分类（角色命中关键词计数）。"""
    if not text or not text.strip():
        return SegmentClassification(text=text or "", roles=[], matched={}, confidence=0.0)
    table = {role: tuple(words) for role, words in (dictionary or DEFAULT_SEMANTIC_DICT).items()}
    scores: dict[str, int] = {}
    matched: dict[str, list[str]] = {}
    for role, words in table.items():
        hits = [w for w in words if w in text]
        if hits:
            scores[role] = len(hits)
            matched[role] = hits
    if not scores:
        return SegmentClassification(text=text, roles=[], matched={}, confidence=0.0)
    total = sum(scores.values())
    ordered = sorted(scores, key=scores.get, reverse=True)
    return SegmentClassification(
        text=text,
        roles=ordered,
        matched={role: matched[role] for role in ordered},
        confidence=round(scores[ordered[0]] / total, 2),
    )


def asset_role_score(asset_tags: Mapping[str, Any]) -> dict[str, float]:
    """素材标签 → 语义角色得分（shot_type 为主，semantic_tags 辅助）。"""
    scores: dict[str, float] = {}
    shot_type = str(asset_tags.get("shot_type", "")).strip()
    if shot_type in ASSET_TAG_ROLE_WEIGHTS:
        role, weight = ASSET_TAG_ROLE_WEIGHTS[shot_type]
        scores[role] = scores.get(role, 0.0) + weight
    for tag in asset_tags.get("semantic_tags", ()) or ():
        if tag in ASSET_TAG_ROLE_WEIGHTS:
            role, weight = ASSET_TAG_ROLE_WEIGHTS[tag]
            scores[role] = scores.get(role, 0.0) + weight
    return scores


def match_segment_to_assets(
    classification: SegmentClassification,
    assets: Sequence[Mapping[str, Any]],
) -> list[AssetMatch]:
    """句子语义角色 ↔ 素材标签加权匹配，返回降序候选（无匹配按 score=0 排在最后）。"""
    if not classification.roles:
        return [AssetMatch(str(a.get("asset_id", a.get("id", i))), 0.0, ["无语义角色"])
                for i, a in enumerate(assets)]
    results: list[AssetMatch] = []
    for index, asset in enumerate(assets):
        asset_id = str(asset.get("asset_id") or asset.get("id") or index)
        role_scores = asset_role_score(asset)
        score = 0.0
        reasons: list[str] = []
        for rank, role in enumerate(classification.roles):
            role_w = 1.0 / (1 + rank)          # 主角色权重更高
            hit = role_scores.get(role, 0.0)
            if hit > 0:
                score += hit * role_w * classification.confidence
                reasons.append(f"{role}↔素材{hit:.1f}")
        # 素材本身优先级作微调（质量优先不破坏语义排序）
        priority = float(asset.get("priority_score", 0.0) or 0.0)
        score += priority / 100.0 * 0.2
        results.append(AssetMatch(asset_id, round(score, 3), reasons))
    results.sort(key=lambda m: -m.score)
    return results


def match_transcript(
    segments: Sequence[Mapping[str, Any]],
    assets: Sequence[Mapping[str, Any]],
    *,
    dictionary: Mapping[str, Sequence[str]] | None = None,
) -> list[dict[str, Any]]:
    """整段配音稿 → 每句的素材候选。segments: [{text, start?, end?}]。"""
    output: list[dict[str, Any]] = []
    for segment in segments:
        text = str(segment.get("text", "")).strip()
        classification = classify_segment(text, dictionary=dictionary)
        candidates = match_segment_to_assets(classification, assets)
        output.append({
            "start": segment.get("start"),
            "end": segment.get("end"),
            "text": text,
            "classification": classification.to_mapping(),
            "candidates": [c.to_mapping() for c in candidates[:5]],
        })
    return output


if __name__ == "__main__":
    import json
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    segments = [
        {"text": "这台设备日产能五百件，效率提升明显", "start": 0.0, "end": 2.5},
        {"text": "车间里都是咱们的生产线", "start": 2.5, "end": 4.0},
        {"text": "想了解可以后台联系我", "start": 4.0, "end": 5.5},
    ]
    assets = [
        {"asset_id": "A1", "shot_type": "production_line", "priority_score": 80},
        {"asset_id": "A2", "shot_type": "product_closeup", "priority_score": 70},
        {"asset_id": "A3", "shot_type": "talking_head", "priority_score": 90},
        {"asset_id": "A4", "shot_type": "workshop", "priority_score": 75},
    ]
    result = match_transcript(segments, assets)
    print(json.dumps(result, ensure_ascii=False, indent=1))
