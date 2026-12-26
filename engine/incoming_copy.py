"""Source-preserving copy intake for a profile-free production request."""
from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

SUPPORTED = {".txt", ".md", ".docx"}
ROLE_LABELS = {"产品": "product", "产品名称": "product", "标题": "headline", "主张": "headline",
               "卖点": "support", "优势": "support", "转化": "cta", "转化语": "cta", "CTA": "cta"}


def read_copy_sources(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise ValueError(f"文案素材不存在: {path}")
    files = sorted(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED) if path.is_dir() else [path]
    if not files:
        raise ValueError("文案目录内没有 TXT/MD/DOCX 文件")
    records = []
    seen: set[str] = set()
    for source in files:
        if source.suffix.lower() not in SUPPORTED:
            raise ValueError(f"当前不支持此文案格式: {source.suffix}; 请使用 TXT/MD/DOCX")
        if source.suffix.lower() == ".docx":
            try:
                with zipfile.ZipFile(source) as archive:
                    info = archive.getinfo('word/document.xml')
                    if info.file_size > 20 * 1024 * 1024:
                        raise ValueError('DOCX 正文解压后超过 20 MB')
                    root = ET.fromstring(archive.read(info))
            except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
                raise ValueError(f'DOCX 损坏或缺少正文: {source.name}') from exc
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            lines = ["".join(t.text or "" for t in p.findall(".//w:t", ns)) for p in root.findall(".//w:p", ns)]
        else:
            lines = source.read_text(encoding="utf-8-sig").splitlines()
        section = "support"
        for line_number, raw in enumerate(lines, 1):
            line = re.sub(r"^\s*(?:#+\s*|[-*]\s+|\d+[.、]\s*)", "", raw).strip()
            if not line:
                continue
            label, separator, value = re.split(r"([:：])", line, maxsplit=1) if re.search(r"[:：]", line) else ("", "", line)
            role = section
            if separator and label in ROLE_LABELS:
                role = ROLE_LABELS[label]
                line = value.strip()
                if not line:
                    section = role
                    continue
            # Enumeration separators split choices; commas preserve conditions and sentence meaning.
            for sentence in re.split(r"[；;。]|(?<![A-Za-z0-9])\s*/\s*(?![A-Za-z0-9])", line):
                sentence = sentence.strip()
                if not sentence:
                    continue
                key = re.sub(r"[\s，,！!？?]", "", sentence)
                if key in seen:
                    continue
                seen.add(key)
                records.append({"id": hashlib.sha256(key.encode()).hexdigest()[:16], "text": sentence,
                                "role": role, "source": str(source.resolve()), "line": line_number})
    if len(records) < 2:
        raise ValueError("至少需要两条有效文案，不能凭空补充卖点")
    return records


def build_incoming_copy(records: list[dict[str, Any]], count: int, seed: int, history=None) -> dict[str, Any]:
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 9:
        raise ValueError("生产数量必须是 1-9 的整数")
    products = [r for r in records if r["role"] == "product"]
    if len(products) > 1:
        raise ValueError("本批文案出现多个产品名称，请按产品分别来料")
    headlines = [r for r in records if r["role"] == "headline"]
    content = [r for r in records if r["role"] == "support"]
    ctas = [r for r in records if r["role"] == "cta"]
    if not headlines:
        headlines, content = content[:1], content[1:]
    if not headlines or not content:
        raise ValueError("需要主张和至少一条不重复的支持文案")
    if any(len(r["text"]) > 42 for r in records):
        raise ValueError("存在超过 42 字的单句，当前排版容量不足；请拆成完整短句，程序不会截断")
    from incoming_planner import compose_packages
    packages = compose_packages(records, count, seed, history)
    return {"generation": "source_materials", "atoms": records, "packages": packages}


def incoming_profile(copy_result: dict[str, Any], music_dir: Path | None) -> dict[str, Any]:
    return {"profile_id": "incoming", "canvas": {"width": 1080, "height": 1920, "fps": 30},
            "safe_rect": {"x": 115, "y": 180, "w": 855, "h": 1140}, "video_types": ["electronic"],
            "video_proposition": {"product": copy_result["packages"][0]["product"]},
            "planning": {"incoming": True, "material_scan_limit": None},
            "data_paths": {"music_dir": str(music_dir.resolve()) if music_dir else None},
            "acceptance": {"char_limits": {"headline": 42, "middle": 42, "cta": 42}}}
