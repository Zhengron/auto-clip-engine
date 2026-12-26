"""SOP §17 发布前验收门禁（P1-4）：字符/安全区/主张/隐私/时长/重复素材/转场全量检查。

每条成片在交付前必须通过本门禁，输出 [PASS/BLOCKED] + 违规明细。
所有阈值来自客户档案或 SOP 基线，通用于任意客户。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

# SOP §7 字符上限
CHAR_LIMITS = {"headline": 8, "cta": 8, "middle": 45}
SAFE_RECT_DEFAULT = {"x": 115, "y": 180, "w": 855, "h": 1140}
ELECTRONIC_DURATION = 12.0
TALKING_DURATION = 15.0
DURATION_TOLERANCE = 0.5


@dataclass
class AcceptanceReport:
    passed: bool
    checks: list[dict[str, Any]] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "blocked": list(self.blocked),
            "checks": self.checks,
        }

    @property
    def summary(self) -> str:
        status = "PASS" if self.passed else "BLOCKED"
        return f"[{status}] {'；'.join(self.blocked) if self.blocked else '全部验收项通过'}"


def check_char_limits(copy_map: Mapping[str, str], *, limits: Mapping[str, int] = CHAR_LIMITS) -> list[str]:
    violations: list[str] = []
    for field_name, limit in limits.items():
        text = str(copy_map.get(field_name, "")).strip()
        if text and len(text) > limit:
            violations.append(f"{field_name} {len(text)} 字超过上限 {limit}: {text}")
    return violations


def check_claims(visible_texts: Sequence[str], *, profile: Mapping[str, Any] | None = None) -> list[str]:
    violations: list[str] = []
    banned_variants: dict[str, list[str]] = {}
    if profile:
        banned_variants = profile.get("banned_claim_variants", {}) or {}
    joined = " ".join(visible_texts)
    for claim_id, variants in banned_variants.items():
        for variant in variants:
            if variant in joined:
                violations.append(f"停用主张变体[{claim_id}]: {variant}")
    for token in ("最", "第一", "唯一", "保证效果", "百分百", "绝对"):
        if token in joined:
            violations.append(f"绝对化用语: {token}")
    return violations


def check_safe_area(overlay_paths: Sequence[str | Path], safe_rect: Mapping[str, int] | None = None) -> list[str]:
    """校验透明叠层可见区域在安全区内（逐图 alpha bbox）。"""
    from PIL import Image

    rect = safe_rect or SAFE_RECT_DEFAULT
    right = rect["x"] + rect["w"]
    bottom = rect["y"] + rect["h"]
    violations: list[str] = []
    for raw in overlay_paths:
        path = Path(raw)
        if not path.is_file():
            violations.append(f"叠层缺失: {path}")
            continue
        try:
            with Image.open(path) as image:
                bbox = image.convert("RGBA").getchannel("A").getbbox()
        except Exception as exc:
            violations.append(f"叠层读取失败 {path.name}: {exc}")
            continue
        if not bbox:
            violations.append(f"叠层空白: {path.name}")
            continue
        if not (bbox[0] >= rect["x"] and bbox[1] >= rect["y"] and bbox[2] <= right and bbox[3] <= bottom):
            violations.append(f"叠层越安全区 {path.name}: bbox={bbox} safe={rect}")
    return violations


def check_duration(actual: float, video_type: str) -> list[str]:
    expected = ELECTRONIC_DURATION if video_type == "electronic" else TALKING_DURATION
    if abs(actual - expected) > DURATION_TOLERANCE:
        return [f"时长 {actual:.2f}s 偏离 {video_type} 目标 {expected}s"]
    return []


def check_no_repeat(asset_paths: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    dupes: list[str] = []
    for path in asset_paths:
        key = Path(path).name
        if key in seen:
            dupes.append(key)
        seen.add(key)
    return [f"同一素材重复使用: {name}" for name in dupes]


def check_source_intervals(intervals):
    import math
    by_source = {}
    for path, start, duration in intervals:
        if not math.isfinite(start) or not math.isfinite(duration) or start < 0 or duration <= 0:
            return ['素材区间数值无效']
        by_source.setdefault(str(Path(path).resolve()).casefold(), []).append((start, start + duration))
    return [f'素材区间重复: {path}' for path, spans in by_source.items()
            if any(a[1] > b[0] + .001 for a, b in zip(sorted(spans), sorted(spans)[1:]))]


def check_privacy(asset_paths: Sequence[str], *, selective_pool_dir: str | Path | None = None) -> list[str]:
    """隐私红线：成片素材必须来自选择性打码池（客户素材）。"""
    if selective_pool_dir is None:
        return []
    pool = Path(selective_pool_dir)
    if not pool.is_dir():
        return [f"选择性打码池不存在: {pool}"]
    allowed = {p.name for p in pool.glob("*.mp4")}
    violations: list[str] = []
    for path in asset_paths:
        name = Path(path).name
        if "customer" in name.lower() and name not in allowed:
            violations.append(f"未打码客户素材进入成片: {name}")
    return violations


def check_transition_budget(transition_count: int, duration_seconds: float) -> list[str]:
    if duration_seconds <= 15:
        budget = 4
    elif duration_seconds <= 30:
        budget = 6
    else:
        budget = max(1, int(duration_seconds // 10) * 3)
    return [f"转场数量 {transition_count} 超过预算 {budget}"] if transition_count > budget else []


def run_acceptance(
    *,
    copy_map: Mapping[str, str] = {},
    visible_texts: Sequence[str] = (),
    overlay_paths: Sequence[str | Path] = (),
    asset_paths: Sequence[str] = (),
    actual_duration: float,
    video_type: str = "electronic",
    transition_count: int = 0,
    selective_pool_dir: str | Path | None = None,
    profile: Mapping[str, Any] | None = None,
    asset_intervals: Sequence[tuple[str, float, float]] | None = None,
) -> AcceptanceReport:
    """综合门禁：任一检查失败即 BLOCKED。"""
    blocked: list[str] = []
    checks: list[dict[str, Any]] = []

    def run(name: str, violations: Sequence[str]) -> None:
        checks.append({"check": name, "passed": not violations, "violations": list(violations)})
        blocked.extend(violations)

    run("字符上限", check_char_limits(copy_map, limits=(profile or {}).get("acceptance", {}).get("char_limits", CHAR_LIMITS)))
    run("主张合规", check_claims(visible_texts, profile=profile))
    run("安全区", check_safe_area(overlay_paths, (profile or {}).get("safe_rect")))
    target = (profile or {}).get('acceptance', {}).get('target_duration')
    duration_errors = check_duration(actual_duration, video_type) if target is None else ([] if abs(actual_duration - float(target)) <= DURATION_TOLERANCE else [f'成片时长 {actual_duration} 偏离计划 {target}'])
    run("成片时长", duration_errors)
    run("素材不重复", check_source_intervals(asset_intervals) if asset_intervals is not None else check_no_repeat(asset_paths))
    run("隐私红线", check_privacy(asset_paths, selective_pool_dir=selective_pool_dir))
    run("转场预算", check_transition_budget(transition_count, actual_duration))
    return AcceptanceReport(passed=not blocked, checks=checks, blocked=blocked)
