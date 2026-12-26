from enum import Enum
from dataclasses import dataclass
from typing import Optional
import logging
from app.config import settings

logger = logging.getLogger(__name__)


class LLMTask(str, Enum):
    PARSE_SCRIPT = "parse_script"
    GENERATE_COPY = "generate_copy"
    STYLE_ANALYSIS = "style_analysis"
    SOP_EXTRACT = "sop_extract"
    SIMPLE_QnA = "simple_qna"


class ASRTask(str, Enum):
    TRANSCRIBE = "transcribe"


ROUTING_TABLE = {
    LLMTask.PARSE_SCRIPT:     {"primary": "cloud", "fallback": "local"},
    LLMTask.GENERATE_COPY:    {"primary": "cloud", "fallback": "local"},
    LLMTask.STYLE_ANALYSIS:   {"primary": "cloud", "fallback": "local"},
    LLMTask.SOP_EXTRACT:      {"primary": "cloud", "fallback": "local"},
    LLMTask.SIMPLE_QnA:       {"primary": "local",  "fallback": None},
    ASRTask.TRANSCRIBE:       {"primary": "local",  "fallback": None},
}


@dataclass
class LLMResponse:
    content: str
    model: str
    usage: dict


@dataclass
class ASRResult:
    text: str
    words: list


class CloudUnavailable(Exception):
    pass


class LocalLLMUnavailable(Exception):
    pass


class AIGateway:
    """Local AI capability unified scheduling gateway"""

    def __init__(self):
        self.local_llm = None   # lazy init
        self.cloud_llm = None
        self.local_asr = None

    def _get_local_llm(self):
        if self.local_llm is None:
            from app.gateway.backends.local_llm import LocalLLMBackend
            self.local_llm = LocalLLMBackend()
        return self.local_llm

    def _get_cloud_llm(self):
        if self.cloud_llm is None:
            from app.gateway.backends.cloud_llm import CloudLLMBackend
            self.cloud_llm = CloudLLMBackend()
        return self.cloud_llm

    def _get_local_asr(self):
        if self.local_asr is None:
            from app.gateway.backends.local_asr import LocalASRBackend
            self.local_asr = LocalASRBackend()
        return self.local_asr

    async def llm_chat(self, task: LLMTask, messages: list[dict], **kwargs) -> LLMResponse:
        route = ROUTING_TABLE[task]

        if settings.offline_mode:
            return await self._get_local_llm().chat(messages, **kwargs)

        if route["primary"] == "cloud":
            try:
                result = await self._get_cloud_llm().chat(messages, **kwargs)
                logger.info(f"LLM task {task.value} routed to cloud")
                return result
            except CloudUnavailable:
                if route["fallback"] == "local":
                    logger.warning(f"Cloud unavailable for {task.value}, falling back to local")
                    result = await self._get_local_llm().chat(messages, **kwargs)
                    return result
                raise

        if route["primary"] == "local":
            result = await self._get_local_llm().chat(messages, **kwargs)
            logger.info(f"LLM task {task.value} routed to local")
            return result

        raise ValueError(f"No route for task: {task}")

    def transcribe(self, audio_path: str) -> ASRResult:
        return self._get_local_asr().transcribe(audio_path)
