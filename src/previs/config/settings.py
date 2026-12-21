from __future__ import annotations
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Core / Existing
    env: str = "local"
    image_endpoint_url: str = "http://host.docker.internal:8188"
    data_dir: str = "/tmp/previs_data"
    event_bus_backend: str = "memory"
    infra_provider: str = "local"

    # Durable Persistence (SQLite WAL)
    sqlite_db_path: str = "/tmp/previs_data/previs_state.db"
    enable_file_locks: bool = True

    # LLM Planner & VLM Visual Critic (Ollama / OpenAI-compatible)
    llm_base_url: str = "http://host.docker.internal:11434"
    llm_model: str = "qwen2.5:7b"
    vlm_model: str = "llava:7b"
    llm_timeout_s: float = 45.0
    vlm_timeout_s: float = 60.0
    require_real_llm: bool = False  # Set True in prod to fail closed if LLM is down

    # Agent Reliability & Policy Enforcement
    tool_timeout_s: float = 120.0
    tool_max_retries: int = 2
    tool_retry_backoff_s: float = 1.5
    enforce_asset_gates: bool = True
    require_all_frames_approved: bool = True
    max_run_budget_usd: float = 2.0
    max_wall_clock_s: float = 900.0
    max_batch_concurrency: int = 2


settings = Settings()
