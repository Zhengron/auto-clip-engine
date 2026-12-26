"""
从 .doc 文件提取文案，生成文字叠加配置
"""
import os
import sys
import struct
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import *

def extract_text_from_doc(doc_path):
    """
    从旧版 .doc 文件提取文本
    .doc 是 OLE2 格式，内部文本以 UTF-16LE 存储
    """
    if not os.path.exists(doc_path):
        print(f"文件不存在: {doc_path}")
        return ""

    with open(doc_path, "rb") as f:
        data = f.read()

    # 方法1：提取所有 UTF-16LE 编码的可读字符序列
    chars = []
    for i in range(0, len(data) - 1, 2):
        code = struct.unpack("<H", data[i : i + 2])[0]
        # 保留 CJK 字符、ASCII 可打印字符、常用标点、换行
        if (
            (0x4E00 <= code <= 0x9FFF)  # CJK 统一汉字
            or (0x3400 <= code <= 0x4DBF)  # CJK 扩展A
            or (0xF900 <= code <= 0xFAFF)  # CJK 兼容汉字
            or (0x3000 <= code <= 0x303F)  # CJK 标点
            or (0xFF00 <= code <= 0xFFEF)  # 全角 ASCII
            or (0x0020 <= code <= 0x007E)  # ASCII 可打印
            or (0x2000 <= code <= 0x206F)  # 通用标点
            or code in (0x000A, 0x000D, 0xFF0D, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D)
        ):
            chars.append(chr(code))

    raw_text = "".join(chars)

    # 清理：合并空白、按换行拆分
    lines = []
    for line in raw_text.replace("\r", "\n").split("\n"):
        clean = "".join(c for c in line.strip() if c.isprintable() or c in "　，。！？：；""''（）【】《》…—·")
        if clean and len(clean) >= 2:
            # 跳过纯英文/乱码行
            chinese_chars = sum(1 for c in clean if "一" <= c <= "鿿")
            if chinese_chars >= 1 or any(
                clean.startswith(p) for p in ["1.", "2.", "3.", "4.", "5.", "6.", "7.", "8.", "9.", "10."]
            ):
                lines.append(clean)

    return "\n".join(lines)

def build_text_overlays_from_doc(doc_path=None):
    """
    从 .doc 提取文案并生成叠加文字配置
    """
    if doc_path is None:
        doc_path = os.path.join(BASE_DIR, "copywriting_examples.doc")

    print("\n" + "=" * 60)
    print("  文案提取")
    print("=" * 60)

    text = extract_text_from_doc(doc_path)

    # 保存提取结果
    output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extracted_text.txt")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(text)

    print(f"\n提取到 {len(text)} 字符，保存至: {output_path}")
    print("\n--- 提取内容预览 ---")
    for line in text.split("\n")[:30]:
        print(f"  {line}")

    # 从提取的内容中识别关键卖点用于视频叠加
    # 策略：筛选包含数字、价格、承诺的行
    key_phrases = []
    for line in text.split("\n"):
        line = line.strip()
        # 识别价格相关
        if any(kw in line for kw in ["2980", "70", "免费", "元", "价", "省钱", "优惠"]):
            key_phrases.append(line)
        # 识别行动号召
        elif any(kw in line for kw in ["联系", "电话", "送货", "上门", "定制", "设计"]):
            key_phrases.append(line)

    print(f"\n识别到 {len(key_phrases)} 个关键卖点:")
    for p in key_phrases:
        print(f"  • {p}")

    # 生成文字叠加配置
    overlays = []
    for i, phrase in enumerate(key_phrases[:6]):
        # 提取短文案（截取前面的部分）
        short = phrase[:20] if len(phrase) > 20 else phrase
        overlays.append({
            "text": short,
            "start": i * 1.8 + 0.5,
            "duration": 1.5,
            "position": "center",
        })

    return overlays

if __name__ == "__main__":
    overlays = build_text_overlays_from_doc()
    print(f"\n最终文字叠加配置:\n{json.dumps(overlays, ensure_ascii=False, indent=2)}")
