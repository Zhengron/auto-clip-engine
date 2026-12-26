import logging

logger = logging.getLogger(__name__)


class FallbackStrategy:
    """Degradation strategy when cloud LLM is unavailable."""

    @staticmethod
    def parse_script_fallback(script_text: str) -> list:
        """Simple sentence-based fallback for script parsing."""
        sentences = [s.strip() for s in script_text.replace("\n", " ").split("。") if s.strip()]
        return [
            {"scene_id": i + 1, "description": s[:60], "keywords": [], "emotion": "calm"}
            for i, s in enumerate(sentences)
        ]
