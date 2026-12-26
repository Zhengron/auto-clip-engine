import httpx
from app.config import settings
from app.gateway.router import LLMResponse, LocalLLMUnavailable


class LocalLLMBackend:
    def __init__(self):
        self.base_url = settings.ollama_base_url
        self.default_model = "qwen2.5:14b"

    async def chat(self, messages: list[dict], **kwargs) -> LLMResponse:
        model = kwargs.get("model", self.default_model)
        prompt = self._format_prompt(messages)

        async with httpx.AsyncClient(timeout=300) as client:
            resp = await client.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": kwargs.get("temperature", 0.7),
                        "num_predict": kwargs.get("max_tokens", 2048),
                    },
                },
            )
            if resp.status_code != 200:
                raise LocalLLMUnavailable(f"Ollama error: {resp.status_code}")

            data = resp.json()
            return LLMResponse(
                content=data["response"],
                model=model,
                usage={"total_tokens": data.get("eval_count", 0)},
            )

    def _format_prompt(self, messages: list[dict]) -> str:
        parts = []
        for m in messages:
            role = m["role"]
            content = m["content"]
            if role == "system":
                parts.append(f"<|system|>\n{content}\n")
            elif role == "user":
                parts.append(f"<|user|>\n{content}\n")
            elif role == "assistant":
                parts.append(f"<|assistant|>\n{content}\n")
        parts.append("<|assistant|>\n")
        return "\n".join(parts)
