from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Single configuration contract for the local prototype profile.

    Kept intentionally explicit: every attribute referenced by runtime code is
    declared here. Deployment-specific services (Postgres, Redis, Kafka,
    cloud object stores) are optional profiles, not silently assumed defaults.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Core runtime / storage
    env: str = "local"
    data_dir: str = "/tmp/previs_data"
    # Deprecated compatibility aliases. RuntimePaths is the canonical source
    # for filesystem locations; these fields exist so old env/config files do
    # not crash imports, but new code must not use them directly.
    local_data_dir: str = ""
    local_state_dir: str = ""
    sqlite_db_path: str = ""
    database_url: str = ""
    sync_database_url: str = ""
    redis_url: str = ""
    persistence_adapter: str = "sqlite"
    event_bus_backend: str = "memory"
    infra_provider: str = "local"
    agent_flow_adapter: str = "default"
    static_flow_adapter: str = "default"

    # Image generation. The default prototype profile is the explicitly
    # labelled placeholder adapter; ComfyUI is an optional external profile.
    image_backend: str = "placeholder"
    image_gen_backend: str = "placeholder"
    image_endpoint_url: str = "http://host.docker.internal:8188"
    require_real_image_backend: bool = False
    strict_backend: bool = False

    # LLM planner / VLM critic (Ollama-compatible local profile)
    llm_base_url: str = "http://host.docker.internal:11434"
    llm_model: str = "qwen2.5:7b"
    planner_backend: str = "deterministic"
    vlm_model: str = "llava:7b"
    vlm_enabled: bool = False
    llm_timeout_s: float = 45.0
    vlm_timeout_s: float = 60.0
    require_real_llm: bool = False

    # Optional external geometry service. Unset means image-to-3D is not
    # available and only the labelled proxy-box geometry path may run.
    image3d_url: str = ""
    image3d_timeout_s: float = 120.0

    # Agent reliability and stage-gate policy
    tool_timeout_s: float = 120.0
    tool_max_retries: int = 2
    tool_retry_backoff_s: float = 1.5
    enforce_asset_gates: bool = True
    require_3d_asset_gates: bool = False
    require_all_frames_approved: bool = True
    max_run_budget_usd: float = 2.0
    max_wall_clock_s: float = 900.0
    max_batch_concurrency: int = 2

    # Export
    ffmpeg_path: str = "ffmpeg"
    animatic_scratch_audio: bool = False
    # Optional evidence web-search provider ("none" | "duckduckgo"). The
    # resolver itself never depends on a search provider being configured.
    evidence_search_provider: str = "none"
    # Self-hosted SearXNG endpoint (bundled in docker-compose); used when
    # evidence_search_provider == "searxng".
    evidence_searxng_url: str = ""
    # Optional Kafka relay for the durable outbox (messaging/kafka_publisher).
    kafka_bootstrap_servers: str = ""
    animatic_fps: int = 12
    animatic_frame_seconds: float = 2.0

    # Screenplay lexicons used by the deterministic parser helpers.
    weather_lexicon: list[str] = [
        "rain",
        "storm",
        "fog",
        "snow",
        "wind",
        "heat",
        "dust",
        "smoke",
    ]
    camera_rig_lexicon: list[str] = [
        "tripod",
        "dolly",
        "crane",
        "gimbal",
        "steadicam",
        "handheld",
        "jib",
        "shoulder rig",
    ]
    sensor_format_lexicon: list[str] = [
        "35mm",
        "65mm",
        "IMAX",
        "Super 35",
        "medium format",
        "large format",
    ]
    surreal_lexicon: list[str] = [
        "dreamlike",
        "surreal",
        "impossible",
        "gravity-defying",
        "melting",
        "floating island",
    ]


settings = Settings()
