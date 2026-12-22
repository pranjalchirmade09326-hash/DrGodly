"""Runtime settings for the multi-agent orchestration service."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    PORT: int = 8018

    # Downstream FHIR & Staging services
    FHIR_SERVER_URL: str = "http://localhost:8001"
    FHIR_GQL_URL: str = "http://localhost:8005"
    FHIR_MCP_URL: str = "http://localhost:8002/mcp"
    FHIR_STAGING_URL: str = "http://localhost:8003/api/v1/staging-records"

    # Google Gemini 2.5 tiers
    GOOGLE_API_KEY: str = ""
    GEMINI_FLASH_MODEL: str = "gemini-2.5-flash"
    GEMINI_PRO_MODEL: str = "gemini-2.5-pro"

    # LangFuse observability
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: str = ""
    LANGFUSE_HOST: str = "https://cloud.langfuse.com"

    # Mem0 & Local SQLite checkpoint / assertion storage
    MEM0_MODE: str = "local"
    AGENTS_DB_PATH: str = "./data/drgodly_agents.db"
    PUBLIC_APP_URL: str = "https://app.drgodly.com"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def has_google_api_key(self) -> bool:
        return bool(
            self.GOOGLE_API_KEY
            and not self.GOOGLE_API_KEY.startswith("your_")
        )

    @property
    def has_langfuse_keys(self) -> bool:
        return bool(
            self.LANGFUSE_PUBLIC_KEY
            and self.LANGFUSE_SECRET_KEY
            and not self.LANGFUSE_PUBLIC_KEY.startswith("your_")
        )


settings = Settings()
