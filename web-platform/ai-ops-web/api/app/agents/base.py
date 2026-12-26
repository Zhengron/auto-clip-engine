from abc import ABC, abstractmethod
from app.agents.pipeline import PipelineContext


class BaseStep(ABC):
    @abstractmethod
    async def execute(self, ctx: PipelineContext) -> PipelineContext:
        pass
