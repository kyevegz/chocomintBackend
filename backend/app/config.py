from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Neon te da algo como: postgresql://usuario:pass@ep-xxx.neon.tech/neondb?sslmode=require
    database_url: str = "sqlite:///./local.db"

    jwt_secret: str = "cambia-esto-por-un-secreto-largo"
    jwt_expire_days: int = 30

    # "claude" o "gemini"
    ai_provider: str = "gemini"
    anthropic_api_key: str = ""
    claude_model: str = "claude-sonnet-5-5"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    # Si el principal está saturado (503) se usa este
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
    # "low" responde mucho más rápido; deja vacío para que el modelo decida
    gemini_thinking: str = "low"

    # Segundos máximos por intento. La app espera hasta 2 intentos (principal + respaldo)
    ai_photo_timeout: float = 75
    ai_pdf_timeout: float = 150

    # Cloudinary: copia el "API environment variable" de tu dashboard
    # (cloudinary://API_KEY:API_SECRET@CLOUD_NAME) o llena las 3 sueltas
    cloudinary_url: str = ""
    cloudinary_cloud_name: str = ""
    cloudinary_api_key: str = ""
    cloudinary_api_secret: str = ""

    # Bases públicas de alimentos
    usda_api_key: str = ""
    off_user_agent: str = "Chocomint/1.0 (proyecto escolar)"

    max_photo_bytes: int = 3 * 1024 * 1024
    max_pdf_bytes: int = 10 * 1024 * 1024

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url
        # SQLAlchemy necesita el driver explícito para psycopg 3
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()