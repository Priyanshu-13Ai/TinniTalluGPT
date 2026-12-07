"""Application configuration loaded from environment variables."""

from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Groq
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_fast_model: str = "openai/gpt-oss-20b"
    groq_max_tokens: int = 4096
    groq_temperature: float = 0.3
    groq_timeout_seconds: float = 60.0

    # App
    app_env: str = "development"
    secret_key: str = "change-me-to-a-random-secret"
    allowed_origins: str = "http://localhost:5173,http://localhost:3000"
    session_expire_hours: int = 168  # 7 days

    # Fixed users (must be set via PRIYANSHU_PASSWORD / VIVEK_PASSWORD in .env)
    priyanshu_password: str = ""
    vivek_password: str = ""

    # Database
    database_url: str = "sqlite+aiosqlite:///./tinnitallu.db"

    # Files
    upload_dir: str = "./uploads"
    max_file_size_mb: int = 20

    # ChromaDB (optional; disabled by default so BM25 SQL retrieval is fast and deterministic)
    enable_chroma: bool = False
    chroma_db_path: str = "./chroma_db"

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    @property
    def async_database_url(self) -> str:
        """Normalize postgres:// or postgresql:// URLs to postgresql+asyncpg://."""
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            return "postgresql+asyncpg://" + url[len("postgres://"):]
        if url.startswith("postgresql://") and "+asyncpg" not in url:
            return "postgresql+asyncpg://" + url[len("postgresql://"):]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
