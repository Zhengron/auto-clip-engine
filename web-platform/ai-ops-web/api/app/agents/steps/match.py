"""Step: 素材-文案匹配 — LLM 全局匹配，遍历所有片段做最优排列组合。"""
import json
import logging
import os
from app.agents.pipeline import PipelineContext, PipelineStatus
from app.gateway.router import LLMTask

logger = logging.getLogger(__name__)


class MatchStep:
    """LLM 语义匹配：为每行字幕文案找到最合适的视频片段。"""

    def __init__(self, gateway):
        self.gateway = gateway

    async def execute(self, ctx: PipelineContext) -> PipelineContext:
        ctx.status = PipelineStatus.MATCHING
        segments = ctx.segments or []
        scenes = ctx.scenes or []

        if not segments:
            raise RuntimeError("没有可用的素材片段。")
        if not scenes:
            raise RuntimeError("没有可匹配的文案。")

        logger.info(f"[Match] 输入: {len(scenes)} 行文案 × {len(segments)} 个片段 "
                     f"(来自 {len(set(s['source_file'] for s in segments))} 个素材文件)")

        # 尝试 LLM 匹配，失败则回退到贪心时长匹配
        try:
            timeline = await self._llm_match(scenes, segments)
            logger.info(f"[Match] LLM 匹配成功，生成 {len(timeline)} 条时间线")
        except Exception as e:
            logger.warning(f"[Match] LLM 匹配失败 ({e})，回退到贪心匹配")
            timeline = self._greedy_match(scenes, segments)
            logger.info(f"[Match] 贪心匹配完成，生成 {len(timeline)} 条时间线")

        # 打印时间线摘要
        sources_used = set()
        for i, evt in enumerate(timeline):
            src_name = os.path.basename(evt["source_file"])
            sources_used.add(src_name)
            logger.info(f"[Match] 第{i+1}段: [{src_name}] {evt['start']:.1f}s→{evt['end']:.1f}s "
                        f"({evt['duration']:.1f}s) ← \"{evt.get('subtitle_text', '')[:40]}\"")

        logger.info(f"[Match] 共用到 {len(sources_used)} 个素材文件: {sources_used}")

        if not timeline:
            raise RuntimeError("脚本分镜与素材匹配失败，请检查脚本和素材。")

        ctx.timeline = timeline
        return ctx

    async def _llm_match(self, scenes: list, segments: list) -> list:
        """LLM 全局匹配：列举所有素材 + 所有文案，让 LLM 选最优排列。"""
        # 构建素材摘要
        source_files = list(dict.fromkeys(s["source_file"] for s in segments))
        material_summary = []
        for i, sf in enumerate(source_files):
            segs_of_source = [s for s in segments if s["source_file"] == sf]
            total_dur = sum(s["duration"] for s in segs_of_source)
            fname = sf.split("\\")[-1].split("/")[-1]
            material_summary.append(
                f"[M{i}] {fname} "
                f"({len(segs_of_source)} 片段, 共 {total_dur:.0f}s, {segs_of_source[0].get('resolution', '?')})"
            )

        # 构建文案摘要
        text_summary = []
        for sc in scenes:
            dur = sc.get("target_duration", 4.0)
            text_summary.append(f"[T{sc['scene_id']}] \"{sc['description']}\" (目标{dur}s)")

        prompt = f"""Match each text caption to the best video material. Return a JSON array.

Available video materials:
{chr(10).join(material_summary)}

Text captions (in order):
{chr(10).join(text_summary)}

Return ONLY valid JSON:
[
  {{"text_id": 1, "material_index": 0, "start_offset": 0.0, "duration": 3.5, "reason": "brief"}},
  ...
]

Rules:
- Each caption MUST match ONE material_index
- start_offset: begin at different positions to show variety (don't always use 0.0)
- Each caption's duration should match the text's target_duration
- Spread captions across DIFFERENT materials when multiple are available
- Each material CAN be reused if needed"""

        result = await self.gateway.llm_chat(
            task=LLMTask.PARSE_SCRIPT,
            messages=[
                {"role": "system", "content": "You are a video editing AI. Match captions to video clips optimally. Return only JSON."},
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
        logger.info(f"[Match] LLM 返回匹配计划: {json.dumps(plan, ensure_ascii=False)[:300]}")

        # 构建时间线
        return self._build_timeline_from_plan(scenes, segments, source_files, plan)

    def _build_timeline_from_plan(self, scenes: list, segments: list,
                                   source_files: list, plan: list) -> list:
        """根据 LLM 匹配计划构建时间线。"""
        timeline = []
        used_ranges = {}  # source_file -> list of (start, end)

        for item in plan:
            text_id = item.get("text_id", 0)
            mat_idx = item.get("material_index", 0)
            start_offset = item.get("start_offset", 0.0)
            req_duration = item.get("duration", 3.5)

            # 找到对应的 scene
            scene = next((s for s in scenes if s["scene_id"] == text_id), None)
            if not scene:
                continue

            # 找到对应素材的片段
            if mat_idx < len(source_files):
                src = source_files[mat_idx]
                src_segs = [s for s in segments if s["source_file"] == src]
            else:
                src_segs = segments

            if not src_segs:
                continue

            # 找 start_offset 附近的最佳片段
            src_segs.sort(key=lambda s: abs(s["start_time"] - start_offset))
            best = src_segs[0]
            actual_start = best["start_time"] + start_offset
            actual_dur = min(req_duration, best["duration"] - start_offset)
            if actual_dur < 1.0:
                actual_dur = req_duration

            # 避免同文件同位置重复
            key = best["source_file"]
            if key not in used_ranges:
                used_ranges[key] = []
            offset_count = sum(1 for r in used_ranges[key]
                               if abs(r[0] - actual_start) < 0.5)
            actual_start += offset_count * 1.5

            used_ranges[key].append((actual_start, actual_start + actual_dur))

            timeline.append({
                "scene_id": scene.get("scene_id"),
                "description": scene.get("description", ""),
                "subtitle_text": scene.get("description", ""),
                "clip_id": best["id"],
                "source_file": best["source_file"],
                "start": round(actual_start, 2),
                "end": round(actual_start + actual_dur, 2),
                "duration": round(actual_dur, 2),
                "emotion": scene.get("emotion", "calm"),
            })

        return timeline

    def _greedy_match(self, scenes: list, segments: list) -> list:
        """回退：贪心时长匹配，优先轮换不同素材文件。"""
        timeline = []
        used_ids = set()
        # 按素材文件分组，轮换使用
        by_source = {}
        for s in segments:
            by_source.setdefault(s["source_file"], []).append(s)

        source_keys = list(by_source.keys())
        source_idx = 0

        for scene in scenes:
            target_dur = scene.get("target_duration", 4.0)

            # 轮换选不同素材文件
            src = source_keys[source_idx % len(source_keys)]
            source_idx += 1
            candidates = [s for s in by_source[src] if s["id"] not in used_ids]
            if not candidates:
                candidates = by_source[src]  # 该源复用

            candidates.sort(key=lambda s: abs(s["duration"] - target_dur))
            best = candidates[0]
            used_ids.add(best["id"])

            clip_dur = min(target_dur, best["duration"])
            timeline.append({
                "scene_id": scene.get("scene_id"),
                "description": scene.get("description", ""),
                "subtitle_text": scene.get("description", ""),
                "clip_id": best["id"],
                "source_file": best["source_file"],
                "start": best["start_time"],
                "end": round(best["start_time"] + clip_dur, 2),
                "duration": round(clip_dur, 2),
                "emotion": scene.get("emotion", "calm"),
            })

        return timeline
