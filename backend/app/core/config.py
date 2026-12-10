from pathlib import Path
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]
ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables or root .env."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Medical Record Intelligence System"
    app_env: str = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Database
    database_url: str = Field(
        default="postgresql+psycopg://medrag:medrag_dev_password@localhost:5432/medrag_db"
    )

    # Qdrant
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""
    qdrant_collection: str = "medical_document_chunks"

    # Security / JWT
    jwt_secret_key: str = "dev-only-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 7

    # Storage
    upload_dir: str = str(ROOT_DIR / "backend" / "storage" / "uploads")
    preview_dir: str = str(ROOT_DIR / "backend" / "storage" / "previews")
    max_upload_size_mb: int = 25

    # OCR
    tesseract_cmd: str = ""

    # AI / LLM
    llm_provider: str = "gemini"
    llm_model: str = "gemini-3.5-flash-lite"
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    llm_api_key: str = ""
    gemini_api_key: str = ""

    @property
    def effective_llm_api_key(self) -> str:
        return (self.llm_api_key or self.gemini_api_key or "").strip()

    # Embeddings
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
