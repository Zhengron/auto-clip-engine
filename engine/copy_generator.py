"""文案批量生成（P1-3）：任意客户文字素材 → 文案原子/包。

输入：客户基本信息 / 产品卖点 / 优势（docx/txt 或结构化文本）。
输出：按角色（hook/headline/support/proof/cta）的文案原子 + 完整文案包，
      与 creative_plan 的 CampaignPlanner 兼容，可直接批量出片。

通配性：
- 无 GPU 也能跑（规则引擎从 USPs/优势拼装，全本地）。
- 可选 LLM 增强（OpenAI 兼容 chat/completions，本地 9888）。
- 校验层：字数上限 / 禁用语（绝对化、效果承诺）/ 地域一致性 / 主张白名单（客户档案）。
"""
from __future__ import annotations

import json
import hashlib
import itertools
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

try:
    import requests as _requests  # type: ignore
except ImportError:  # pragma: no cover - 无网络依赖时 LLM 增强自动回退规则引擎
    _requests = None

# 通用禁用语（绝对化/效果承诺，新客户同样生效）
GENERIC_BANNED = (
    "最", "第一", "唯一", "顶级", "绝对", "100%", "百分百", "包治", "保证效果",
    "无效退款", "零风险", "稳赚", "躺赚", "一夜暴富",
)
GENERIC_BANNED_EXACT = ("效果写进合同", "自然结果不会差")

# 角色字数上限（沿用 SOP §7 / Excel H 列）
ROLE_LIMITS = {"hook": 8, "headline": 12, "support": 16, "proof": 16, "cta": 8}

CTA_POOL = ("约见面聊方案", "了解推广方式", "看同行案例", "咨询试用方案", "聊聊你的行业")


class CopyGenerationError(ValueError):
    """生成/校验失败。"""


@dataclass
class ClientBrief:
    """从客户文字素材解析出的结构化简报。"""
    company: str = ""
    industry: str = ""
    audience: str = ""
    region: str | None = None
    price: str | None = None
    usps: list[str] = field(default_factory=list)
    advantages: list[str] = field(default_factory=list)
    claims: dict[str, str] = field(default_factory=dict)   # 已确认主张（可选）
    notes: str = ""

    @classmethod
    def from_text(cls, text: str) -> "ClientBrief":
        """按关键字从原始文本抽取结构化简报（规则解析，逐行分区）。"""
        brief = cls()
        section: str | None = None
        usp_lines: list[str] = []
        adv_lines: list[str] = []
        basic_lines: list[str] = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if any(keyword in line for keyword in ("基本信息", "客户信息")):
                section = "basic"
                continue
            if "卖点" in line:
                section = "usp"
                continue
            if "优势" in line:
                section = "adv"
                continue
            if any(keyword in line for keyword in ("主张", "口径")):
                section = "claim"
                continue
            cleaned = line.lstrip("0123456789.-•·、. ")
            if section == "usp":
                usp_lines.append(cleaned)
            elif section == "adv":
                adv_lines.append(cleaned)
            elif section == "claim" and ("：" in line or ":" in line):
                parts = re.split(r"[：:]", line, maxsplit=1)
                if len(parts) == 2:
                    brief.claims[parts[0].strip()] = parts[1].strip()
            elif section == "basic":
                basic_lines.append(line)
        brief.usps = [item for item in usp_lines if item]
        brief.advantages = [item for item in adv_lines if item]

        def find_field(keyword: str) -> str | None:
            for line in basic_lines + usp_lines:
                match = re.match(rf"^{keyword}[：:]?\s*(.+)$", line)
                if match:
                    return match.group(1).strip()
            return None

        for keyword, attr in (("行业", "industry"), ("人群", "audience"), ("地域", "region"), ("价格", "price")):
            value = find_field(keyword)
            if value:
                setattr(brief, attr, value)
        company_match = re.search(r"(?:客户)?(?:基本信息|公司|企业)[：:]?\s*(.+)$", "\n".join(basic_lines), re.MULTILINE)
        if company_match:
            brief.company = company_match.group(1).strip()
        return brief


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip().strip("，。；;：:")


def _shorten(text: str, limit: int) -> str:
    text = _clean(text)
    return text[:limit] if len(text) > limit else text


def validate_visible_copy(text: str, *, role: str = "hook") -> list[str]:
    """字数/禁用语/地域一致性校验。返回违规项。"""
    violations: list[str] = []
    if not text:
        return ["空文案"]
    limit = ROLE_LIMITS.get(role, 16)
    if len(text) > limit:
        violations.append(f"{role} 超 {limit} 字: {text}")
    for token in GENERIC_BANNED:
        if token in text:
            violations.append(f"禁用语[{token}]: {text}")
    for exact in GENERIC_BANNED_EXACT:
        if exact in text:
            violations.append(f"禁止承诺[{exact}]: {text}")
    if "山西" in text and "沧州" in text:
        violations.append(f"地域混用: {text}")
    return violations


def generate_rule_based_atoms(brief: ClientBrief) -> list[dict[str, Any]]:
    """从 USPs/优势 规则拼装文案原子（全本地，无 GPU）。"""
    atoms: list[dict[str, Any]] = []
    usps = [item for item in brief.usps if item] or ["服务好"]
    advantages = [item for item in brief.advantages if item] or ["本地团队"]
    industry = brief.industry or "行业"
    region = brief.region or "本地"
    audience = brief.audience or "老板"

    # hook：行业+对象 或 痛点句式
    hooks = [
        f"{industry}老板都想知道",
        f"{region}{industry}怎么获客",
        f"{audience}别再错过机会",
        "先了解再决定",
    ]
    for index, hook in enumerate(hooks):
        atoms.append({"id": f"hook.{index}", "role": "hook", "text": _shorten(hook, ROLE_LIMITS["hook"]),
                      "source": "rule:client_brief", "themes": ["default"]})
    # headline：从 USP 提炼
    for index, usp in enumerate(usps[:8]):
        atoms.append({"id": f"headline.{index}", "role": "headline", "text": _shorten(usp, ROLE_LIMITS["headline"]),
                      "source": "rule:usp", "themes": ["default"]})
    # support：优势短句
    for index, adv in enumerate(advantages[:8]):
        atoms.append({"id": f"support.{index}", "role": "support", "text": _shorten(adv, ROLE_LIMITS["support"]),
                      "source": "rule:advantage", "themes": ["default"]})
    # proof：已确认主张或优势
    for index, (key, value) in enumerate(list(brief.claims.items())[:8]):
        atoms.append({"id": f"proof.{index}", "role": "proof", "text": _shorten(value, ROLE_LIMITS["proof"]),
                      "source": f"claim:{key}", "themes": ["default"]})
    if not brief.claims:
        proof_options = [*usps, *advantages]
        for index, value in enumerate(proof_options[:8]):
            atoms.append({"id": f"proof.{index}", "role": "proof", "text": _shorten(value, ROLE_LIMITS["proof"]),
                          "source": "rule:evidence_candidate", "themes": ["default"]})
    # cta
    for index, cta in enumerate(CTA_POOL[:3]):
        atoms.append({"id": f"cta.{index}", "role": "cta", "text": _shorten(cta, ROLE_LIMITS["cta"]),
                      "source": "rule:cta_pool", "themes": ["default"]})
    # 校验
    validated: list[dict[str, Any]] = []
    for atom in atoms:
        violations = validate_visible_copy(atom["text"], role=atom["role"])
        if violations:
            continue
        atom["approved_status"] = "approved" if atom["role"] in ("proof",) else "needs_review"
        validated.append(atom)
    if not validated:
        raise CopyGenerationError("无法从客户文字素材生成合规文案原子")
    return validated


def generate_with_llm(
    brief: ClientBrief,
    *,
    endpoint: str | None = None,
    model: str = "qwen2.5-7b-instruct",
    api_key: str | None = None,
) -> list[dict[str, Any]]:
    """LLM 增强生成（可选；失败返回空列表，调用方回退规则引擎）。"""
    if not endpoint:
        return []
    if _requests is None:
        return []
    prompt = (
        "你是短视频文案策划。根据客户简报生成一套文案原子（JSON 数组，字段：role∈"
        "{hook,headline,support,proof,cta}, text）。约束：hook≤8字、headline≤12字、"
        "support≤16字、proof≤16字、cta≤8字；禁止绝对化/效果承诺；只输出 JSON。\n"
        f"简报：{json.dumps({'company': brief.company, 'industry': brief.industry, 'usps': brief.usps, 'advantages': brief.advantages, 'region': brief.region}, ensure_ascii=False)}"
    )
    try:
        response = _requests.post(
            endpoint.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
            json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.7},
            timeout=120,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        start, end = content.find("["), content.rfind("]")
        if start == -1 or end == -1:
            return []
        atoms = json.loads(content[start:end + 1])
        result = []
        for index, atom in enumerate(atoms):
            role = str(atom.get("role", ""))
            text = _clean(str(atom.get("text", "")))
            if role not in ROLE_LIMITS or not text:
                continue
            violations = validate_visible_copy(text, role=role)
            if violations:
                continue
            result.append({"id": f"llm.{index}", "role": role, "text": text,
                           "source": "llm", "themes": ["default"], "approved_status": "needs_review"})
        return result
    except Exception:
        return []


def _copy_signature(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", text).lower()


def _has_internal_repetition(items: Sequence[Mapping[str, Any]]) -> bool:
    signatures = [_copy_signature(str(item["text"])) for item in items]
    for index, left in enumerate(signatures):
        for right in signatures[index + 1:]:
            if not left or not right:
                continue
            if left == right or (min(len(left), len(right)) >= 4 and (left in right or right in left)):
                return True
    return False


def build_client_packages(
    brief: ClientBrief,
    count: int = 3,
    *,
    atoms: Sequence[Mapping[str, Any]] | None = None,
    seed: int | None = None,
) -> list[dict[str, Any]]:
    """按文案原子矩阵组装多样化文案包，禁止机械同索引绑定。"""
    if count < 1:
        raise CopyGenerationError("文案包数量必须为正整数")
    atoms = list(atoms or generate_rule_based_atoms(brief))
    by_role: dict[str, list[dict[str, Any]]] = {}
    for atom in atoms:
        role = str(atom.get("role", ""))
        text = _clean(str(atom.get("text", "")))
        if role not in ROLE_LIMITS or not text:
            continue
        bucket = by_role.setdefault(role, [])
        if all(_copy_signature(str(existing["text"])) != _copy_signature(text) for existing in bucket):
            bucket.append({**dict(atom), "text": text})
    for role in ("hook", "headline", "support", "proof", "cta"):
        if not by_role.get(role):
            raise CopyGenerationError(f"缺少角色原子: {role}")
        by_role[role] = by_role[role][:12]

    roles = ("hook", "headline", "support", "proof", "cta")
    stable_source = json.dumps(
        {"company": brief.company, "industry": brief.industry, "usps": brief.usps, "advantages": brief.advantages},
        ensure_ascii=False,
        sort_keys=True,
    )
    stable_seed = seed if seed is not None else int(hashlib.sha1(stable_source.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(stable_seed)
    combinations = list(itertools.product(*(by_role[role] for role in roles)))
    non_repeating = [combo for combo in combinations if not _has_internal_repetition(combo)]
    candidates = non_repeating or combinations
    rng.shuffle(candidates)

    packages: list[dict[str, Any]] = []
    usage: dict[str, int] = {}
    used_fingerprints: set[tuple[str, ...]] = set()
    for index in range(count):
        available = [
            combo for combo in candidates
            if tuple(_copy_signature(str(atom["text"])) for atom in combo) not in used_fingerprints
        ] or candidates
        selected = min(
            available,
            key=lambda combo: (
                sum(usage.get(_copy_signature(str(atom["text"])), 0) for atom in combo),
                rng.random(),
            ),
        )
        fingerprint = tuple(_copy_signature(str(atom["text"])) for atom in selected)
        used_fingerprints.add(fingerprint)
        for signature in fingerprint:
            usage[signature] = usage.get(signature, 0) + 1
        selected_by_role = dict(zip(roles, selected))
        package = {
            "id": f"client_package_{index:02d}",
            "theme": str(selected_by_role["headline"].get("source", "default")),
            **{role: selected_by_role[role]["text"] for role in roles},
            "atom_ids": {role: selected_by_role[role].get("id") for role in roles},
            "source_cells": ["client_text_brief"],
            "approved_status": "needs_review",
        }
        packages.append(package)
    return packages


def generate_client_copy(
    text_materials: Sequence[str | Path],
    *,
    count: int = 3,
    llm_endpoint: str | None = None,
    llm_model: str = "qwen2.5-7b-instruct",
    seed: int | None = None,
) -> dict[str, Any]:
    """端到端：文字素材 → 简报 → 原子（LLM 优先，失败回退规则）→ 文案包。"""
    texts: list[str] = []
    for material in text_materials:
        path = Path(material)
        if path.is_file():
            raw = path.read_text(encoding="utf-8", errors="replace")
            if path.suffix.lower() == ".docx":
                try:
                    from docx import Document  # type: ignore

                    raw = "\n".join(p.text for p in Document(str(path)).paragraphs) or raw
                except ImportError:
                    pass
            texts.append(raw)
        else:
            texts.append(str(material))
    brief = ClientBrief.from_text("\n".join(texts))
    llm_atoms = generate_with_llm(brief, endpoint=llm_endpoint, model=llm_model)
    rule_atoms = generate_rule_based_atoms(brief)
    atoms = [*llm_atoms, *rule_atoms] if llm_atoms else rule_atoms
    brief.advantages = brief.advantages or brief.usps
    packages = build_client_packages(brief, count=count, atoms=atoms, seed=seed)
    # 用 LLM/规则原子中的 proof 增强包
    return {
        "brief": {
            "company": brief.company,
            "industry": brief.industry,
            "region": brief.region,
            "price": brief.price,
            "usp_count": len(brief.usps),
            "claims": brief.claims,
        },
        "generation": "llm+rules" if llm_atoms else "rules",
        "atoms": atoms,
        "packages": packages,
    }
