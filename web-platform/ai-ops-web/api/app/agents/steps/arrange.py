"""Step: AI 编排 — 按样片模板，从文案池选句 + 排序 + 素材多样化匹配。"""
import json
import logging
import os
from app.agents.pipeline import PipelineContext, PipelineStatus
from app.gateway.router import LLMTask

logger = logging.getLogger(__name__)


class ArrangeStep:
    """按样片编辑模板编排：选N条文案 → 排序 → 每条配不同素材。"""

    def __init__(self, gateway):
        self.gateway = gateway

    async def execute(self, ctx: PipelineContext) -> PipelineContext:
        ctx.status = PipelineStatus.MATCHING
        segments = ctx.segments or []
        if not segments:
            raise RuntimeError("没有可用的素材片段。")

        template = ctx.sop_config.get("edit_template", {})
        target_shots = template.get("shot_count", 8)
        target_dur = template.get("avg_shot_duration", 3.0)

        # 1. 文案池
        text_pool = self._parse_text_pool(ctx.script_text)
        if not text_pool:
            raise RuntimeError("没有可用的文案。")

        # 2. 素材摘要
        material_summary = self._build_material_summary(segments)

        logger.info(f"[Arrange] 模板: {target_shots}镜 × ~{target_dur}s/镜")
        logger.info(f"[Arrange] 文案池 {len(text_pool)}条, 素材 {len(material_summary)}个文件")

        # 3. 编排
        try:
            timeline = await self._llm_arrange(text_pool, material_summary,
                                                segments, template)
        except Exception as e:
            logger.warning(f"[Arrange] LLM 编排失败 ({e})，使用默认排列")
            timeline = self._default_arrange(text_pool, segments, material_summary,
                                              template)

        if not timeline:
            raise RuntimeError("编排失败。")

        # 统计素材使用情况
        used = {}
        for evt in timeline:
            src = os.path.basename(evt["source_file"])
            used[src] = used.get(src, 0) + 1
        logger.info(f"[Arrange] {len(timeline)}条时间线, 用到{len(used)}个素材: "
                    f"{dict(list(used.items())[:10])}")

        ctx.timeline = timeline
        return ctx

    # ─── 文案解析 ───

    def _parse_text_pool(self, text: str) -> list[dict]:
        lines = [s.strip() for s in text.replace("\r\n", "\n").split("\n") if s.strip()]
        pool = []
        for i, line in enumerate(lines):
            if len(line) < 3:
                continue
            dur = max(2.0, round(len(line) / 4.0, 1))
            pool.append({"id": i + 1, "text": line, "chars": len(line),
                         "target_duration": dur})
        return pool

    # ─── 素材摘要 ───

    def _build_material_summary(self, segments: list) -> list[dict]:
        groups = {}
        for s in segments:
            src = s["source_file"]
            if src not in groups:
                groups[src] = {
                    "index": len(groups),
                    "file": os.path.basename(src),
                    "path": src,
                    "category": os.path.basename(os.path.dirname(src)),
                    "total_duration": 0,
                    "segment_count": 0,
                    "resolution": s.get("resolution", "?"),
                    "segments": [],
                }
            groups[src]["total_duration"] += s["duration"]
            groups[src]["segment_count"] += 1
            groups[src]["segments"].append(s)
        return list(groups.values())

    # ─── LLM 编排 ───

    async def _llm_arrange(self, text_pool: list, mat: list, segments: list,
                            template: dict) -> list:
        mat_lines = [f"[M{m['index']}] {m['file']} ({m['category']}, "
                      f"{m['total_duration']:.0f}s, {m['resolution']})"
                      for m in mat]

        text_lines = [f"[T{t['id']}] \"{t['text']}\" ({t['chars']}字)"
                      for t in text_pool]

        n = template.get("shot_count", 8)
        avg = template.get("avg_shot_duration", 3.0)

        first_candidates = [m["index"] for m in mat
                            if "第一个画面" in m["category"] or "必须出现" in m["category"]]

        prompt = f"""Plan a douyin short video edit (no voiceover, text+BGM only).

Edit template from reference video:
- {n} shots, ~{avg}s each
- Total: ~{n * avg:.0f}s

Available materials ({len(mat)} files):
{chr(10).join(mat_lines)}

Available captions ({len(text_pool)} lines):
{chr(10).join(text_lines)}
"""
        if first_candidates:
            prompt += f"\nCRITICAL: Shot 1 MUST use material[{first_candidates[0]}]."

        prompt += f"""

Pick exactly {n} captions. Arrange in logical order.
IMPORTANT: Use DIFFERENT material_index for each caption when possible.
Do NOT reuse the same material_index consecutively.

Return ONLY JSON:
{{"captions": [{{"text_id": 1, "material_index": 0, "duration": {avg}}}, ...]}}"""

        result = await self.gateway.llm_chat(
            task=LLMTask.STYLE_ANALYSIS,
            messages=[
                {"role": "system",
                 "content": "You are a video editor. Plan short video edits. Return only JSON."},
                {"role": "user", "content": prompt},
            ],
            max_tokens=4096,
        )
        content = result.content
        if "```" in content:
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
        plan = json.loads(content)
        return self._plan_to_timeline(plan.get("captions", []), text_pool, mat, segments)

    def _plan_to_timeline(self, plan: list, text_pool: list,
                           mat: list, segments: list) -> list:
        timeline = []
        used = {}  # source → count

        for item in plan:
            tid = item.get("text_id", 0)
            midx = item.get("material_index", 0)
            dur = item.get("duration", 3.0)

            cap = next((t for t in text_pool if t["id"] == tid), None)
            if not cap:
                continue

            if midx < len(mat):
                src = mat[midx]["path"]
            else:
                src = mat[0]["path"]

            src_segs = [s for s in segments if s["source_file"] == src]
            if not src_segs:
                continue

            # 同一素材多次使用时偏移起始位置
            cnt = used.get(src, 0)
            used[src] = cnt + 1
            seg_idx = cnt % len(src_segs)
            best = src_segs[seg_idx]
            actual_start = best["start_time"] + (cnt * 1.5)
            actual_dur = min(dur, best["duration"] - (actual_start - best["start_time"]), 6.0)
            if actual_dur < 1.0:
                actual_dur = dur

            timeline.append({
                "scene_id": len(timeline) + 1,
                "description": cap["text"],
                "subtitle_text": cap["text"],
                "source_file": src,
                "start": round(actual_start, 2),
                "end": round(actual_start + actual_dur, 2),
                "duration": round(actual_dur, 2),
                "emotion": "calm",
            })

        return timeline

    # ─── 默认编排（无 LLM）─ 强制素材多样化 ───

    def _default_arrange(self, text_pool: list, segments: list,
                          mat: list, template: dict) -> list:
        target_shots = min(template.get("shot_count", 8), len(text_pool))
        avg_dur = template.get("avg_shot_duration", 3.0)

        # 找"第一个画面必须出现"的素材 → 放第一位
        first_mats = [m for m in mat if "第一个画面" in m["category"] or "必须出现" in m["category"]]
        other_mats = [m for m in mat if m not in first_mats]

        # 素材轮换队列：首素材 + 其他素材打乱 + 补充重复
        material_queue = first_mats + other_mats
        if not material_queue:
            raise RuntimeError("没有可用素材")

        # 选取文案：均匀采样（不取前N条，而是从池子中间隔取样）
        pool_size = len(text_pool)
        if pool_size <= target_shots:
            selected = text_pool[:]
        else:
            step = pool_size / target_shots
            selected = [text_pool[int(i * step)] for i in range(target_shots)]

        timeline = []
        for i, cap in enumerate(selected):
            # 轮换素材：优先用不同的文件
            m = material_queue[i % len(material_queue)]
            src = m["path"]
            src_segs = m["segments"]

            # 同一个素材多次使用 → 换不同片段 + 偏移
            reuse_count = sum(1 for evt in timeline if evt["source_file"] == src)
            seg_idx = reuse_count % len(src_segs)
            best = src_segs[seg_idx]
            actual_start = best["start_time"] + reuse_count * 2.0
            actual_dur = min(avg_dur, best["duration"] - (actual_start - best["start_time"]), 6.0)
            if actual_dur < 1.0:
                actual_dur = avg_dur

            timeline.append({
                "scene_id": i + 1,
                "description": cap["text"],
                "subtitle_text": cap["text"],
                "source_file": src,
                "start": round(actual_start, 2),
                "end": round(actual_start + actual_dur, 2),
                "duration": round(actual_dur, 2),
                "emotion": "calm",
            })

        return timeline
