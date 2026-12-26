from __future__ import annotations

import re
from typing import Any

from .models import SkillProfile, new_id


RULE_KEYWORDS = {
    "clip": ["剪辑", "节奏", "片段", "镜头", "转场", "成片"],
    "caption": ["字幕", "标题", "文案", "字体", "字号", "颜色"],
    "material": ["素材", "样片", "客户", "现场", "口播", "logo"],
    "compliance": ["不能", "禁止", "必须", "隐私", "打码", "审核"],
    "output": ["比例", "时长", "分辨率", "格式", "导出", "发布"],
}


def learn_skill(employee_id: str, name: str, source_text: str, source_type: str = "text") -> SkillProfile:
    text = source_text.strip()
    summary = summarize(text)
    rules = extract_rules(text)
    if not rules:
        rules = [{
            "category": "general",
            "rule_key": "operator_note",
            "rule_value": text[:300] or "使用默认岗位工作流",
            "enforcement": "flexible",
        }]
    return SkillProfile(
        id=new_id("skill"),
        employee_id=employee_id,
        name=name.strip() or "未命名 SOP",
        source_type=source_type,
        source_text=text,
        summary=summary,
        rules=rules,
    )


def summarize(text: str) -> str:
    cleaned = " ".join(text.split())
    if not cleaned:
        return "默认岗位流程，无额外 SOP。"
    if len(cleaned) <= 120:
        return cleaned
    return cleaned[:117] + "..."


def extract_rules(text: str) -> list[dict[str, Any]]:
    lines = [
        re.sub(r"^[\s\d.\-、)）]+", "", line).strip()
        for line in re.split(r"[\r\n]+", text)
    ]
    rules: list[dict[str, Any]] = []
    for line in lines:
        if len(line) < 3:
            continue
        category = categorize(line)
        enforcement = "required" if any(word in line for word in ["必须", "不能", "禁止", "一定", "务必"]) else "flexible"
        rules.append({
            "category": category,
            "rule_key": key_from_line(line),
            "rule_value": line,
            "enforcement": enforcement,
        })
    return rules[:40]


def categorize(line: str) -> str:
    for category, words in RULE_KEYWORDS.items():
        if any(word in line for word in words):
            return category
    return "general"


def key_from_line(line: str) -> str:
    key = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "_", line[:24]).strip("_")
    return key or "rule"
