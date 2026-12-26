"""Step: 文案解析 — 纯BGM模式下按换行拆字幕段，口播模式仍走 LLM 拆镜。"""
import json
from app.agents.pipeline import PipelineContext, PipelineStatus
from app.gateway.router import LLMTask


class ParseScriptStep:
    def __init__(self, gateway):
        self.gateway = gateway

    async def execute(self, ctx: PipelineContext) -> PipelineContext:
        ctx.status = PipelineStatus.PARSING

        # 有参考样片 = 纯 BGM 文字模式：按换行拆分，每行按字数算时长
        if ctx.reference_video:
            ctx.scenes = self._split_text_lines(ctx.script_text)
        else:
            ctx.scenes = await self._llm_split(ctx.script_text)

        return ctx

    def _split_text_lines(self, text: str) -> list:
        """纯 BGM 模式：按换行拆分文案，每行按字数分配显示时长（3~5字/秒）。"""
        lines = [s.strip() for s in text.replace("\r\n", "\n").split("\n") if s.strip()]
        if not lines:
            lines = [text.strip()]
        scenes = []
        for i, line in enumerate(lines):
            char_count = len(line)
            # 中文字幕阅读速度约 3-5 字/秒，基准 4 字/秒，最少 2 秒
            duration = max(2.0, round(char_count / 4.0, 1))
            scenes.append({
                "scene_id": i + 1,
                "description": line,
                "keywords": [],
                "emotion": "calm",
                "target_duration": duration,
            })
        return scenes

    async def _llm_split(self, script_text: str) -> list:
        """口播模式：LLM 拆分口播脚本为分镜列表（保留原有逻辑）。"""
        prompt = f"""Split the following voiceover script into shot list. Return as JSON.

Script:
{script_text}

Return format:
[
  {{"scene_id": 1, "description": "one-line shot description", "keywords": ["kw1", "kw2", "kw3"], "emotion": "calm/energetic/warm/professional"}},
  ...
]

Rules:
- Each shot no more than 5 seconds of spoken content
- Keep content identical to original
"""

        try:
            result = await self.gateway.llm_chat(
                task=LLMTask.PARSE_SCRIPT,
                messages=[
                    {"role": "system", "content": "You are a professional video script breakdown specialist."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=4096,
            )
            content = result.content
            if "```" in content:
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
            return json.loads(content)
        except Exception:
            sentences = [s.strip() for s in script_text.replace("\n", " ").split("。") if s.strip()]
            return [
                {"scene_id": i + 1, "description": s[:50], "keywords": [], "emotion": "calm"}
                for i, s in enumerate(sentences)
            ]
