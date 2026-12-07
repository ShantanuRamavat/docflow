from app.config import Settings
from app.llm.base import LLMClient


def build_client(spec: str, settings: Settings) -> LLMClient:
    """spec is 'heuristic', 'gemini:<model>' or 'openai:<model>'."""
    if spec == "heuristic":
        from app.llm.heuristic import HeuristicClient

        return HeuristicClient()
    provider, _, model = spec.partition(":")
    if provider == "gemini":
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not set")
        from app.llm.gemini import GeminiClient

        return GeminiClient(model, settings.gemini_api_key, settings.llm_timeout_s, settings.llm_max_retries)
    if provider == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        from app.llm.openai_client import OpenAIClient

        return OpenAIClient(model, settings.openai_api_key, settings.llm_timeout_s, settings.llm_max_retries)
    raise ValueError(f"unknown model spec {spec!r}")
