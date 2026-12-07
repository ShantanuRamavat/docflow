from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    env: str = "dev"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'docflow.db').as_posix()}"

    # Auth: the Next.js server signs a short-lived HS256 JWT for every proxied call.
    api_jwt_secret: str = "dev-secret-change-me-dev-secret-change-me"
    api_jwt_audience: str = "docflow-api"

    # Storage: "s3" in production, "local" for development.
    storage_backend: str = "local"
    local_storage_dir: str = str(BACKEND_DIR / "data" / "uploads")
    s3_bucket: str = ""
    aws_region: str = "us-east-1"
    # Vercel (4.5 MB) and Lambda (6 MB) cap request bodies; the web app shrinks photos before upload.
    max_upload_mb: float = 4.0

    # Models, written as "provider:model" (gemini, openai) or "heuristic".
    extraction_model: str = "gemini:gemini-3.5-flash-lite"
    agent_model: str = "gemini:gemini-3.5-flash-lite"
    extraction_prompt_version: str = "extraction_v1"
    agent_prompt_version: str = "decision_v1"
    gemini_api_key: str = ""
    openai_api_key: str = ""

    # Reliability limits.
    llm_timeout_s: float = 45.0
    llm_max_retries: int = 3
    agent_max_tool_calls: int = 6
    agent_deadline_s: float = 120.0

    # How a new request gets processed: "background" (after the response, same process), "sync" (inside the
    # request) or "lambda" (asynchronous self-invocation; the production setting on AWS Lambda).
    process_mode: str = "background"

    # Tracing (Langfuse is used only when both keys are set).
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    cors_origins: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
