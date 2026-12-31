import os
from pathlib import Path
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict

# Base directory is the project root (where .env and app/ live)
BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    # Server settings
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    debug: bool = True
    cors_origins: str = "*"
    allow_test_auth: bool = False  # TESTS ONLY: lets the "testclient" User-Agent act as the default user. Never enable in production.

    # Google Meet Bot settings
    bot_display_name: str = "AI Meeting Bot"
    chrome_user_data_dir: str = "./data/browser_profile"
    headless: bool = False

    # Storage and database ("sqlite" for local dev, "supabase" for production)
    data_dir: str = "./data"
    database_url: str = "sqlite:///./data/meetings.db"
    db_provider: str = "sqlite"
    supabase_url: str = ""
    supabase_db_url: str = ""  # Postgres connection string (Supabase > Connect > Transaction pooler)
    supabase_service_role_key: str = ""

    # Audio Capture settings (Phase 3)
    audio_sample_rate: int = 16000
    audio_channels: int = 1
    audio_device_index: Optional[int] = None
    audio_enable_whisper_resample: bool = True

    # Speech-to-Text settings ("deepgram" for production, "whisper" for local fallback)
    stt_provider: str = "deepgram"
    deepgram_api_key: str = ""
    deepgram_model: str = "nova-3"
    deepgram_language: str = "multi"

    # Browser extension (Zorva Recorder)
    extension_ids: str = ""   # comma-separated Chrome extension IDs allowed to call the API
    max_upload_mb: int = 500  # reject uploads bigger than this
    audio_retention_days: int = 0  # delete audio older than this at startup (0 = keep forever)

    whisper_model: str = "base"
    whisper_device: str = "auto"
    whisper_compute_type: str = "default"
    whisper_language: Optional[str] = None
    whisper_beam_size: int = 5
    whisper_model_dir: Optional[str] = None

    # Ollama LLM settings (Phase 5 — kept for legacy compat, no longer used by default)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:latest"

    # Gemini API settings (Phase 5 — active LLM provider)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    gemini_fallback_model: str = ""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def resolved_data_dir(self) -> Path:
        p = Path(self.data_dir)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()

    @property
    def meetings_dir(self) -> Path:
        return self.resolved_data_dir / "meetings"

    @property
    def extension_id_set(self) -> set:
        return {x.strip() for x in self.extension_ids.split(",") if x.strip()}

    @property
    def browser_profile_dir(self) -> Path:
        p = Path(self.chrome_user_data_dir)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()

    @property
    def database_label(self) -> str:
        return "supabase-postgres" if self.db_provider.lower() == "supabase" else str(self.db_file_path)

    @property
    def db_file_path(self) -> Path:
        if self.database_url.startswith("sqlite:///"):
            raw_path = self.database_url.replace("sqlite:///", "", 1)
            p = Path(raw_path)
            return p if p.is_absolute() else (BASE_DIR / p).resolve()
        return self.resolved_data_dir / "meetings.db"


settings = Settings()
