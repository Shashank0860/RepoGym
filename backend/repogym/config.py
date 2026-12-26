from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "sqlite:///./repogym.db"
    repository_root: str = "./data/repositories"
    max_zip_bytes: int = 30 * 1024 * 1024
    max_extract_bytes: int = 100 * 1024 * 1024
    max_files: int = 5000
    max_github_bytes: int = 30 * 1024 * 1024
    cors_origins: list[str] = ["http://localhost:3000"]
    ai_endpoint: str | None = None
    ai_model: str | None = None
    ai_api_key: str | None = None
    ai_timeout_seconds: float = 30.0
    model_config = SettingsConfigDict(env_file=".env", env_prefix="REPOGYM_", extra="ignore")

settings = Settings()
