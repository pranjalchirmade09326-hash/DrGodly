from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    HTTP_CLIENT: str = "http://localhost:8001"
    OPENAPI_SPEC: str = "http://localhost:8001/openapi.json"
    IAM_JWKS_URL: str = "http://localhost:5001/api/auth/jwks"
    IAM_ISSUER: str = "http://localhost:5001"
    SKIP_AUTH_IN_DEV: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )


settings = Settings()
