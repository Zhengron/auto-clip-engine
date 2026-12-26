import httpx
from app.config import settings
from app.gateway.router import LLMResponse, CloudUnavailable


class CloudLLMBackend:
    def __init__(self):
        self.api_key = settings.cloud_llm_api_key
        self.api_url = settings.cloud_llm_api_url
        self.provider = settings.cloud_llm_provider

    async def chat(self, messages: list[dict], **kwargs) -> LLMResponse:
        if self.provider == "anthropic":
            return await self._call_anthropic(messages, **kwargs)
        elif self.provider in ("openai", "deepseek"):
            return await self._call_openai(messages, **kwargs)
        raise ValueError(f"Unsupported provider: {self.provider}")

    async def _call_anthropic(self, messages, **kwargs):
        system_msg = None
        user_messages = []
        for m in messages:
            if m["role"] == "system":
                system_msg = m["content"]
            else:
                user_messages.append(m)

        payload = {
            "model": kwargs.get("model", "claude-sonnet-4-20250514"),
            "max_tokens": kwargs.get("max_tokens", 4096),
            "messages": user_messages,
        }
        if system_msg:
            payload["system"] = system_msg

        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{self.api_url}/v1/messages",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=payload,
            )
            if resp.status_code != 200:
                raise CloudUnavailable(f"Claude API error: {resp.status_code}")

            data = resp.json()
            return LLMResponse(
                content=data["content"][0]["text"],
                model=data["model"],
                usage=data.get("usage", {}),
            )

    async def _call_openai(self, messages, **kwargs):
        default_model = "deepseek-chat" if self.provider == "deepseek" else "gpt-4o"
        payload = {
            "model": kwargs.get("model", default_model),
            "messages": messages,
            "max_tokens": kwargs.get("max_tokens", 4096),
        }
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{self.api_url}/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            if resp.status_code != 200:
                raise CloudUnavailable(f"OpenAI API error: {resp.status_code}")

            data = resp.json()
            return LLMResponse(
                content=data["choices"][0]["message"]["content"],
                model=data["model"],
                usage=data.get("usage", {}),
            )
