---
name: autoclip-core-points-layout
description: Short-video editing style rules for auto_clip core-point promotional videos. Use when generating factory/service vertical videos from old-sample-video, new-sample-video, screenshot-for-getting-font, requirement.txt, 文案要求样例_clean.txt, or when updating auto_clip typography, copy pools, region-safe copy matching, and rich layout families.
---

# Auto Clip Core-Point Layout

Use this skill when `clip_editor` generates or improves `D:\Codex\auto_clip` vertical factory/service promotional videos.

## Source Priority

1. Read the current `D:\Codex\material\文案要求样例_clean.txt`; do not rely on stale hardcoded text.
2. Treat `requirement.txt` 的“在意点” as “核心点 / 关键点 / 注意事项”; do not render “在意点” literally.
3. Integrate both reference rounds: `old-sample-video` controls copy-type mapping, `new-sample-video` controls core-point placement, and `screenshot-for-getting-font` enriches typography, colors, bottom panels, strokes, and label backgrounds.

## Copy Mapping

- “第一种视频” maps to `old-sample-video/第一种视频示例1.mp4`.
- “第二种视频” maps to `old-sample-video/第二种视频示例1.mp4` and `old-sample-video/第二种视频示例2.mp4`.
- Store first lines, advantages, and conversion lines as arrays. Randomize combinations, de-duplicate within one video, and keep key information visible.
- Normalize price copy to include units: use `2980元` or `2980元/月`; never render bare `2980月`.
- Keep region consistent. If any selected line says 山西/太原, all regional lines must be 山西/太原 or neutral. If any selected line says 沧州, all regional lines must be 沧州 or neutral.
- Avoid banned wording: `代运营`, `获客`, `引流`, `私信`, `联系`, `咨询`, `点击主页电话`, `主页联系`, and direct `点击` CTA wording. Replace with `短视频服务`, `找客户`, `后台`, `对接`, `问询`, `查看`, or similar neutral wording.

## Requirement Layout Rules

- Put the core business or business-plus-hook in line 1 or line 2.
- Keep the main focus line within 7 Chinese characters where possible; 8 is acceptable when punctuation is ignored.
- Use 1-2 top lines by default; do not exceed 3 top lines.
- Use mid-screen copy for scene labels, target audience, product/spec list, or concrete explanation of the hook.
- Use lower-screen copy for advantages, proof, process, or conversion text. Keep it concise but large enough to read.

## Typography Catalog

Use at least 8-9 families per larger batch; for 20-24 videos, cycle each family 2-3 times instead of outputting only three styles.

- Do not convert black reference screenshots into full-screen black videos. Use the screenshot typography only: red/cream kicker, blue/white hero text, green checks, gold underlines, red boxes, vertical proof bars, and local translucent text panels over real footage.
- Use Song type only when it is visibly bold: apply 6-8 px stroke and faux-bold offset drawing. If the renderer cannot make Song bold enough, use heavy sans/black font instead.
- Enlarge lower-screen text by default. Proof/CTA text should read as a major visual element, not a small subtitle.
- Never hard-cut a long sentence. Prefer compact full sentences; otherwise wrap lines, reduce font size, or move the text block. Do not render incomplete fragments.
- Use translucent background boxes only around the current paragraph. Avoid full-width bottom slabs unless the reference explicitly requires it; purple/white/yellow label backgrounds must align to the actual text width and height.

- `type1_price_stack`: old first sample. Microsoft YaHei/heavy sans, purple slab `#2b2372`, yellow/white mixed headline, red/white second line, white box with purple text, large lower CTA.
- `type2_song_report`: old second sample 1. Bold simulated Song style; red title with white stroke, large yellow pill, dark green label, “近日 报道”, yellow review pill. Keep all sizes larger than earlier drafts.
- `type2_red_factory`: old second sample 2. Heavy sans, red title with white stroke, yellow line with red stroke, red rectangle with white text, enlarged bottom proof/CTA.
- `hd_bubble_factory`: screenshot 1. Huge white/black headline, yellow rounded pill, red text with white stroke, dense lower fact stack in alternating white/yellow.
- `hd_black_benefits`: screenshot 2. Full black base, red/cream top line, huge blue/white hero text, green check boxes, gold/yellow underlined benefits.
- `hd_savings_panel`: screenshot 3. Semi-transparent gray top band, red Song kicker, slate-gray large headline with white glow, orange-red rectangular label.
- `hd_service_card`: screenshot 4. Black card, blue/white main title, red box, white process line, bottom proof block with vertical cyan bar.
- `hd_price_offer`: screenshot 5. Translucent gray band, yellow headline, red/blue price row, yellow pill, red/white sticker, bottom gray band with yellow proof.
- `interest_talker`: new sample 1. Gray top band, focused 1-2 lines, yellow/white emphasis, mid/lower core-point line.
- `top_pill_case`: new sample 2. Yellow rounded focus label, red/white outlined second line, short location/caption.
- `storefront_cta`: new sample 3. Dark top band, Song-style notice, mid/lower conversion cue with visual arrow.
- `info_panel`: hybrid gray-panel/Song layout for explanatory trust copy.

## Color And Stroke Anchors

- Bright yellow: `#ffe600`, `#ffe100`.
- Red: `#e31320`, `#d71d33`, `#c9151b`.
- Blue: `#1a61c9`, `#204f9f`, `#244f91`.
- Purple slab: `#2b2372`.
- Dark green label: `#06160e`.
- Orange-red label: `#e85a3a`.
- Use black or gray translucent bands around 35-50% opacity behind top captions on busy footage.
- Main headlines should usually be 82-116 px; second/third lines 60-80 px; lower proof/CTA 56-84 px. Use 5-10 px stroke and drop shadow when footage is busy.

## Production Rules

- Output vertical 9:16, 1080x1920, around 9-12 seconds unless requested otherwise.
- Preserve privacy blur on customer-site footage.
- Rotate/crop source clips through the existing preprocess pipeline before assembly.
- Add BGM at consistent volume and keep end fade-out.
- Validate with `auto_clip/test_runner.py`, then generate a smoke batch and inspect representative frames before final output.
