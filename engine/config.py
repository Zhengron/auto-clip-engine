"""
Unified configuration for auto_clip.

The copy/layout layer is intentionally data-driven: every generated video draws
from the latest clean copy pools, keeps Shanxi/Cangzhou wording consistent, and
cycles through old-sample, new-sample, and HD-screenshot typography families.
"""
from __future__ import annotations

import os
import random
from itertools import count
from pathlib import Path


# Paths
CODE_DIR = Path(__file__).resolve().parent
PROJECT_FOLDER_NAME = "tiktok-agency-ai-enablement"
PROJECT_ROOT = next((parent for parent in (CODE_DIR, *CODE_DIR.parents) if parent.name == PROJECT_FOLDER_NAME), CODE_DIR.parent)
ASSET_DIR = PROJECT_ROOT / "source_assets"
if (ASSET_DIR / "material").exists():
    ASSET_DIR = ASSET_DIR / "material"
# Before the one-time folder migration, retain the old flat layout.
if not ASSET_DIR.exists():
    ASSET_DIR = PROJECT_ROOT / "material"
BASE_DIR = str(PROJECT_ROOT)
SAMPLE_DIR = str(ASSET_DIR / "old-sample-video")
RAW_DIR = str(ASSET_DIR)
OUTPUT_DIR = str(CODE_DIR / "output")
PROCESSED_DIR = str(CODE_DIR / "processed")
TEMP_DIR = str(CODE_DIR / "temp")


CATEGORIES = {
    "customer_site": "customer_on_camera_must_blur",
    "our_office": "office_environment_blur_customers",
    "broll": "broll_selective_privacy",
}

ORIENTATION_DIRS = {
    "vertical": "vertical",
    "rotate_ccw": "rotate_ccw",
    "rotate_ccw": "rotate_ccw",
    "horizontal": "horizontal",
}


# Output
OUTPUT_WIDTH = 1080
OUTPUT_HEIGHT = 1920
OUTPUT_FPS = 30
OUTPUT_DURATION = 10.0
OUTPUT_CODEC = "libx264"
OUTPUT_CRF = 23
OUTPUT_AUDIO_CODEC = "aac"
OUTPUT_AUDIO_BITRATE = "128k"
PREPROCESS_FPS = 30
PREPROCESS_WIDTH = 1080
PREPROCESS_HEIGHT = 1920


# Face blur
BLUR_CATEGORIES = ["customer_site"]
BLUR_KERNEL = (31, 31)
FACE_DETECT_SCALE = 1.1
FACE_DETECT_NEIGHBORS = 5


TEMPLATE_TYPE1 = {
    "name": "快节奏展示型",
    "clip_sequence": [
        {"category": "broll", "duration": 0.8, "label": "开场钩子"},
        {"category": "customer_site", "duration": 2.0, "label": "客户案例A"},
        {"category": "our_office", "duration": 2.0, "label": "团队/过程"},
        {"category": "customer_site", "duration": 4.0, "label": "核心案例展示"},
        {"category": "our_office", "duration": 1.2, "label": "结尾号召"},
    ],
    "transition": "fade",
    "transition_duration": 0.2,
}

TEMPLATE_TYPE2 = {
    "name": "信任建立型",
    "clip_sequence": [
        {"category": "our_office", "duration": 0.8, "label": "快速开场"},
        {"category": "customer_site", "duration": 2.1, "label": "客户见证A"},
        {"category": "our_office", "duration": 4.8, "label": "核心展示"},
        {"category": "customer_site", "duration": 2.5, "label": "结尾见证"},
    ],
    "transition": "fade",
    "transition_duration": 0.3,
}


# Latest copy pools from material/copywriting_examples_clean.txt.
# "工厂拍摄短视频2980月" is normalized to "2980元/月" because the user
# clarified the price wording must carry 元 / 元/月.
POOL_TYPE1_LINE1 = [
    "2980元试做短视频一个月",
    "2980元/月上门拍摄短视频",
    "山西本土短视频运营团队",
    "帮工厂在线上找到客户",
    "工厂拍摄短视频2980元/月",
    "短视频拍摄2980元托管",
    "工厂拍摄 先试用再合作",
    "短视频运营全托管",
    "10年专业短视频运营团队",
    "沧州本土短视频运营团队",
]

POOL_TYPE1_LINE23 = [
    "效果满意再正式合作",
    "文案剪辑全包",
    "保姆式服务 文案剪辑全包",
    "文案脚本+现场拍摄+人工剪辑",
    "先体验觉得效果好再正式合作",
    "先试用效果好再正式合作",
    "不到一个员工的工资，7个人服务你",
    "从策划文案到拍摄剪辑全流程包办",
    "文案我写 拍摄我拍 运营我做",
    "全山西有超过1000家企业老板选择",
    "和超过30个不同行业的龙头企业在合作",
    "同行工厂案例随时可查",
    "各行各业都有落地案例可查",
    "超70人的团队 规模看得见",
    "全省各地市有单独的项目经理",
    "各个地市都有项目经理负责",
    "口播视频 产品视频 广告视频 IP人设视频",
    "文案脚本 现场拍摄 人工剪辑 模特演员全包",
    "服务过超千家企业",
    "真正懂山西本土市场的短视频运营团队",
    "全山西都给你过去拍",
    "全沧州有超过1000家企业老板选择",
    "真正懂沧州本土市场的短视频运营团队",
    "全沧州都给你过去拍",
]

POOL_TYPE1_CTA = [
    "你在沧州哪里 我过来拍",
    "附近工厂案例随时可查",
    "你说行业 我们出给你方案",
    "后台找我了解下不吃亏",
    "找我了解下我是如何做到的",
    "后台获取我们运营的账号",
    "点头像我们给您免费诊断账号",
    "发位置 只要在山西我都去找你拍",
    "查看工业区本地工厂案例",
    "发送附近工厂案例",
    "获取同行案例全套资料",
    "查看建材行业落地案例",
    "查看制造业落地案例",
    "你在山西哪里 我过来拍",
    "发位置 只要在沧州我都去找你拍",
]

POOL_TYPE2_LINE1 = [
    "太原短视频运营团队的硬核实力",
    "揭秘太原一家70人短视频运营团队",
    "沧州一家敢把效果写进合同的拍摄公司",
    "沧州又出一家黑马短视频公司",
    "沧州一家敢试用的短视频公司",
]

POOL_TYPE2_CTA = [
    "某建材厂老板：试了一个月，来了十几个精准客户",
    "设备厂负责人：试错成本低，不用怕盲目投钱",
    "建材厂老板：不用外出跑业务，每天都有客户主动找上门",
    "制造企业王总：合作后线上问询量翻了几倍",
    "某工程老板：不用出差，客户自己找上门了",
    "某钢结构厂负责人：省心，我只需要跟进客户就行",
]


BANNED_REPLACEMENTS = {
    "点击主页电话": "查看主页信息",
    "主页联系": "主页对接",
    "点击咨询": "后台了解",
    "代运营": "短视频服务",
    "获客": "找客户",
    "引流": "带来访问",
    "私信": "后台",
    "联系": "对接",
    "咨询": "问询",
    "点击": "查看",
}

DISPLAY_REPLACEMENTS = {
    "不到一个员工的工资，7个人服务你": "不到一人工资 7人服务",
    "不到一个员工的工资 7个人服务你": "不到一人工资 7人服务",
    "后台获取我们运营的账号": "后台获取运营账号",
    "点头像我们给您免费诊断账号": "点头像 免费诊断账号",
    "发位置 只要在山西我都去找你拍": "山西范围 都能上门拍",
    "发位置 只要在沧州我都去找你拍": "沧州范围 都能上门拍",
    "真正懂山西本土市场的短视频运营团队": "懂山西本土市场",
    "真正懂沧州本土市场的短视频运营团队": "懂沧州本土市场",
}


REGIONS = ("山西", "沧州")


def sanitize_text(text: str) -> str:
    text = str(text)
    for bad, replacement in BANNED_REPLACEMENTS.items():
        text = text.replace(bad, replacement)
    for old, new in DISPLAY_REPLACEMENTS.items():
        text = text.replace(old, new)
    return text.replace("2980月", "2980元/月")


def infer_region(text: str | None) -> str | None:
    if not text:
        return None
    if "沧州" in text:
        return "沧州"
    if "山西" in text or "太原" in text:
        return "山西"
    return None


def region_ok(text: str, region: str) -> bool:
    if region == "山西":
        return "沧州" not in text
    if region == "沧州":
        return "山西" not in text and "太原" not in text and "全省" not in text
    return True


def choose_region(seed_text: str | None = None) -> str:
    return infer_region(seed_text) or random.choice(REGIONS)


def filter_by_region(pool: list[str], region: str) -> list[str]:
    filtered = [sanitize_text(x) for x in pool if region_ok(sanitize_text(x), region)]
    return filtered or [sanitize_text(x) for x in pool]


def sample_unique(pool: list[str], n: int) -> list[str]:
    pool = list(dict.fromkeys(pool))
    if len(pool) <= n:
        return pool[:]
    return random.sample(pool, n)


def pick_type1_copy() -> dict[str, str]:
    line1 = sanitize_text(random.choice(POOL_TYPE1_LINE1))
    region = choose_region(line1)
    adv_pool = filter_by_region(POOL_TYPE1_LINE23, region)
    cta_pool = filter_by_region(POOL_TYPE1_CTA, region)
    combos = sample_unique(adv_pool, 4)
    while len(combos) < 4:
        candidate = sanitize_text(random.choice(adv_pool))
        if candidate not in combos:
            combos.append(candidate)
    return {
        "region": region,
        "line1": line1,
        "adv1": combos[0],
        "adv2": combos[1],
        "adv3": combos[2],
        "adv4": combos[3],
        "cta": sanitize_text(random.choice(cta_pool)),
    }


def pick_type2_copy() -> dict[str, str]:
    line1 = sanitize_text(random.choice(POOL_TYPE2_LINE1))
    region = choose_region(line1)
    adv_pool = filter_by_region(POOL_TYPE1_LINE23, region)
    cta_pool = [sanitize_text(x) for x in POOL_TYPE2_CTA]
    combos = sample_unique(adv_pool, 4)
    while len(combos) < 4:
        candidate = sanitize_text(random.choice(adv_pool))
        if candidate not in combos:
            combos.append(candidate)
    return {
        "region": region,
        "line1": line1,
        "adv1": combos[0],
        "adv2": combos[1],
        "adv3": combos[2],
        "adv4": combos[3],
        "cta": random.choice(cta_pool),
    }


def pick_texts_type1():
    copy = pick_type1_copy()
    return copy["line1"], [copy["adv1"], copy["adv2"], copy["adv3"]], copy["cta"]


def pick_texts_type2():
    copy = pick_type2_copy()
    return copy["line1"], [copy["adv1"], copy["adv2"]], copy["cta"]


def short_focus(text: str, fallback: str = "工厂拍摄") -> str:
    text = sanitize_text(text)
    for key in ["短视频运营", "短视频拍摄", "上门拍摄", "先试用", "本土团队", "工厂拍摄", "找到客户", "敢试用"]:
        if key in text:
            return key[:8]
    compact = "".join(ch for ch in text if ch not in " ，,。：:！!、/“”\"")
    return compact[:8] or fallback


def compact_proof(text: str) -> str:
    text = sanitize_text(text)
    proof_map = [
        ("省心", "省心 跟进客户就行"),
        ("不用出差", "不用出差 客户上门"),
        ("主动找上门", "客户主动找上门"),
        ("问询量翻", "线上问询翻几倍"),
        ("十几个精准客户", "来了十几个客户"),
        ("试错成本低", "试错成本低"),
    ]
    for key, value in proof_map:
        if key in text:
            return value
    if "：" in text:
        text = text.split("：", 1)[1]
    compact = "".join(ch for ch in text if ch not in " ，,。：:！!、/“”\"")
    return compact[:12] or "案例真实可查"


def make_headline_spans(text: str) -> list[dict[str, str]]:
    text = sanitize_text(text)
    if "2980" in text:
        before, _, after = text.partition("2980")
        spans: list[dict[str, str]] = []
        if before:
            spans.append({"text": before, "fill": "#ffffff", "stroke": "#111111", "stroke_width": "6"})
        spans.append({"text": "2980", "fill": "#ffe600", "stroke": "#111111", "stroke_width": "6"})
        if after:
            spans.append({"text": after, "fill": "#ffffff", "stroke": "#111111", "stroke_width": "6"})
        return spans
    for word in ["山西", "沧州", "工厂", "拍摄", "试用", "团队", "客户", "短视频"]:
        if word in text:
            a, _, b = text.partition(word)
            return [
                {"text": a, "fill": "#ffffff", "stroke": "#111111", "stroke_width": "6"},
                {"text": word, "fill": "#ffe600", "stroke": "#111111", "stroke_width": "6"},
                {"text": b, "fill": "#ffffff", "stroke": "#111111", "stroke_width": "6"},
            ]
    return [{"text": text, "fill": "#ffe600", "stroke": "#111111", "stroke_width": "6"}]


FONT_TYPE1 = "font_yahei.ttc"
FONT_TYPE2A = "font_hei.ttf"
FONT_TYPE2B = "font_hei.ttf"

TYPE1_STYLES = ["type1_price_stack", "hd_bubble_factory", "hd_price_offer", "interest_talker"]
TYPE2A_STYLES = ["type2_song_report", "hd_black_benefits", "hd_savings_panel", "top_pill_case"]
TYPE2B_STYLES = ["type2_red_factory", "hd_service_card", "storefront_cta", "info_panel"]
_STYLE_COUNTERS = {
    "type1": count(),
    "type2a": count(),
    "type2b": count(),
}


def _next_style(kind: str, styles: list[str], forced_layout: str | None = None) -> str:
    if forced_layout:
        return forced_layout
    idx = next(_STYLE_COUNTERS[kind])
    return styles[idx % len(styles)]


def _type1_spec(copy: dict[str, str], layout: str) -> dict:
    common = {
        "layout": layout,
        "font": FONT_TYPE1,
        "headline_spans": make_headline_spans(copy["line1"]),
        "line2": copy["adv1"],
        "line3": copy["adv2"],
        "line4": copy["cta"],
        "bottom": [copy["adv3"], copy["adv4"], copy["cta"]],
    }
    if layout == "hd_bubble_factory":
        common.update({
            "font": "font_hei.ttf",
            "hero": "重磅爆料！",
            "pill": short_focus(copy["line1"], "工厂拍摄"),
            "red": copy["line1"],
            "facts": [copy["adv1"], copy["adv2"], copy["adv3"], copy["adv4"], copy["cta"]],
        })
    elif layout == "hd_price_offer":
        common.update({
            "font": "font_hei.ttf",
            "title": copy["line1"],
            "price": "2980元/月",
            "suffix": "上门拍摄短视频",
            "pill": copy["adv1"],
            "sticker": "免费诊断 免费方案",
            "bottom": copy["cta"],
        })
    elif layout == "interest_talker":
        common.update({
            "font": "font_hei.ttf",
            "focus": short_focus(copy["line1"]),
            "subline": copy["adv1"],
            "mid_prefix": copy["region"],
            "mid_focus": short_focus(copy["adv2"], "工厂案例"),
            "footer": copy["cta"],
        })
    return common


def _type2a_spec(copy: dict[str, str], layout: str) -> dict:
    common = {
        "layout": layout,
        "font": "font_song.ttf",
        "title": copy["line1"],
        "yellow": copy["adv1"],
        "green": copy["adv2"],
        "topic": random.choice(["本地短视频团队", "工厂案例实拍", "上门拍摄现场", "工厂老板关注"]),
        "review": copy["cta"],
    }
    if layout == "hd_black_benefits":
        common.update({
            "font": "font_hei.ttf",
            "kicker": "重磅官宣！工厂老板关注",
            "hero": short_focus(copy["line1"], "短视频服务"),
            "benefits": [copy["adv1"], copy["adv2"], copy["adv3"]],
        })
    elif layout == "hd_savings_panel":
        common.update({
            "font": "font_hei.ttf",
            "kicker": copy["region"] + "本地服务",
            "headline": short_focus(copy["line1"], "短视频团队"),
            "pill": copy["adv1"],
            "quote": copy["cta"],
        })
    elif layout == "top_pill_case":
        common.update({
            "font": "font_hei.ttf",
            "focus": short_focus(copy["line1"], "本地团队"),
            "subline": copy["adv1"],
            "location": copy["region"] + "工厂拍摄中",
            "caption": copy["cta"],
        })
    return common


def _type2b_spec(copy: dict[str, str], layout: str) -> dict:
    common = {
        "layout": layout,
        "font": FONT_TYPE2B,
        "title": copy["line1"],
        "yellow": copy["adv1"],
        "red_box": random.choice([
            "文案脚本 现场拍摄 人工剪辑全包",
            "口播 产品 广告 IP人设视频都能做",
            "策划文案 拍摄剪辑 全流程包办",
        ]),
        "white": copy["adv3"],
        "bottom": copy["cta"],
    }
    if layout == "hd_service_card":
        common.update({
            "font": "font_hei.ttf",
            "title": copy["region"] + "本土团队",
            "left": "总部一站式服务：",
            "box": "先试用",
            "detail": "策划-文案-拍摄-剪辑-案例复盘",
            "proof": [copy["adv1"], compact_proof(copy["cta"])],
        })
    elif layout == "storefront_cta":
        common.update({
            "font": "font_hei.ttf",
            "focus": copy["line1"],
            "subline": copy["adv1"],
            "mid": copy["adv2"],
            "cta": copy["cta"],
        })
    elif layout == "info_panel":
        common.update({
            "font": "font_hei.ttf",
            "kicker": copy["region"] + "本地服务",
            "headline": copy["line1"],
            "pill": copy["adv1"],
            "quote": copy["cta"],
        })
    return common


def build_texts_type1(forced_layout: str | None = None) -> dict:
    copy = pick_type1_copy()
    return _type1_spec(copy, _next_style("type1", TYPE1_STYLES, forced_layout))


def build_texts_type2a(forced_layout: str | None = None) -> dict:
    copy = pick_type2_copy()
    return _type2a_spec(copy, _next_style("type2a", TYPE2A_STYLES, forced_layout))


def build_texts_type2b(forced_layout: str | None = None) -> dict:
    copy = pick_type2_copy()
    return _type2b_spec(copy, _next_style("type2b", TYPE2B_STYLES, forced_layout))


def build_all_style_specs_for_test() -> list[dict]:
    specs: list[dict] = []
    for layout in TYPE1_STYLES:
        specs.append(build_texts_type1(forced_layout=layout))
    for layout in TYPE2A_STYLES:
        specs.append(build_texts_type2a(forced_layout=layout))
    for layout in TYPE2B_STYLES:
        specs.append(build_texts_type2b(forced_layout=layout))
    return specs


BGM_DIR = os.path.join(BASE_DIR, "auto_clip", "bgm")
BGM_TRACKS = ["invincible.mp3", "dramatic strings.mp3"]

for d in [OUTPUT_DIR, PROCESSED_DIR, TEMP_DIR, BGM_DIR]:
    os.makedirs(d, exist_ok=True)
