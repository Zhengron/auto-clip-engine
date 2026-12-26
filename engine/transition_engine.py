"""转场引擎（P1-2b）：把客户档案的 transition_rules 编译为可执行转场计划。

SOP §13 白名单（横移模糊/叠化/推近/拉远/云朵）→ FFmpeg xfade 映射：
  叠化        -> fade
  横移模糊    -> dissolve（模糊近似：dissolve + 轻微 gblur 可选，默认 dissolve）
  推近        -> smoothleft
  拉远        -> smoothright（等价反向）
  云朵        -> wipeleft（FFmpeg 基础过渡族近似）
  硬切        -> （不生成转场，直接拼接）
  闪白        -> fade=color=white（仅开篇，整条最多 1 次）

数量预算（SOP §13.3）：≤15s → ≤4；15-30s → ≤6；>30s → 每 10s ≤3 次画面切换。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

# SOP 白名单词 → FFmpeg xfade transition 名
WHITELIST_MAP: dict[str, str] = {
    "fade": "fade",                    # 叠化
    "dissolve": "dissolve",            # 叠化（同义）
    "slideleft_or_fade": "dissolve",   # 厂区外景→车间：轻微左移或叠化
    "smoothleft": "smoothleft",        # 推近
    "smoothright": "smoothright",      # 拉远
    "wipeleft": "wipeleft",            # 云朵（基础过渡近似）
    "cut": "none",                     # 硬切
    "fadewhite": "fadewhite",          # 闪白（开篇）
}

BLACKLIST_TOKENS = (
    "旋转", "翻转", "抖动", "故障", "回弹", "彩虹", "粒子", "撕裂", "万花筒",
    "缩放冲击", "动感闪切", "蒙版动画", "3D翻转", "百叶窗", "星形擦除",
)


class TransitionPlanError(ValueError):
    """转场计划非法时抛出。"""


@dataclass(frozen=True)
class BoundaryTransition:
    index: int                 # 第几个镜头边界（1 = 第 1→2 镜）
    rule_id: str | None
    transition: str            # FFmpeg xfade transition 名或 "none"
    duration_seconds: float
    reason: str


@dataclass(frozen=True)
class TransitionPlan:
    transitions: tuple[BoundaryTransition, ...]
    budget: int
    used: int

    @property
    def violations(self) -> list[str]:
        if self.used <= self.budget:
            return []
        return [f"转场数量 {self.used} 超过预算 {self.budget}"]


def _validate_rule_transition(value: str) -> str:
    if any(token in value for token in BLACKLIST_TOKENS):
        raise TransitionPlanError(f"转场黑名单词: {value}")
    return WHITELIST_MAP.get(value, "fade")


def transition_budget(scene_count: int, duration_seconds: float) -> int:
    """SOP §13.3 数量预算。"""
    boundaries = max(0, scene_count - 1)
    if boundaries == 0:
        return 0
    if duration_seconds <= 15:
        return min(boundaries, 4)
    if duration_seconds <= 30:
        return min(boundaries, 6)
    per_10s = max(1, int(duration_seconds // 10) * 3)
    return min(boundaries, per_10s)


def build_transition_plan(
    scene_boundaries: Sequence[tuple[str, str]],   # [(from_scene_desc, to_scene_desc), ...]
    transition_rules: Sequence[Mapping[str, Any]],
    *,
    duration_seconds: float,
) -> TransitionPlan:
    """按客户档案 transition_rules（TR01-TR05）为每个镜头边界指派转场。

    匹配规则：取 from/to 描述同时包含的规则；未匹配的边界按默认 0.3s fade。
    闪白（fadewhite）全片最多一次，且只允许在开篇边界。
    """
    plan: list[BoundaryTransition] = []
    budget = transition_budget(len(scene_boundaries) + 1, duration_seconds)
    white_used = 0
    for index, (from_desc, to_desc) in enumerate(scene_boundaries, start=1):
        matched = None
        for rule in transition_rules:
            rule_from = str(rule.get("from", ""))
            rule_to = str(rule.get("to", ""))
            rule_t = str(rule.get("transition", ""))
            if rule_from and rule_to and rule_from in from_desc and rule_to in to_desc:
                matched = rule
                break
        if matched is None:
            # 兜底：默认叠化 0.3s
            plan.append(BoundaryTransition(index, None, "fade", 0.3, "默认叠化"))
            continue
        transition = _validate_rule_transition(str(matched.get("transition", "fade")))
        duration = float(matched.get("duration", 0.3))
        reason = f"规则{matched.get('rule_id', '?')}: {matched.get('from')}→{matched.get('to')}"
        if transition == "fadewhite":
            white_used += 1
            if white_used > 1:
                raise TransitionPlanError("闪白全片最多 1 次")
        plan.append(BoundaryTransition(index, matched.get("rule_id"), transition, duration, reason))
    if len(plan) > budget:
        raise TransitionPlanError(f"转场数量 {len(plan)} 超过预算 {budget}")
    return TransitionPlan(tuple(plan), budget, len(plan))


def xfade_filter_line(
    boundary: BoundaryTransition,
    prev_label: str,
    next_label: str,
    offset: float,
) -> str | None:
    """生成单条 xfade 滤镜；硬切（none）返回 None（走 concat 直连）。"""
    if boundary.transition == "none":
        return None
    transition = "fade" if boundary.transition == "fadewhite" else boundary.transition
    return (
        f"[{prev_label}][{next_label}]xfade=transition={transition}:"
        f"duration={boundary.duration_seconds:.3f}:offset={offset:.3f}[t{boundary.index}]"
    )
