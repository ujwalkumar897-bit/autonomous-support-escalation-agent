import os
from dataclasses import dataclass

DEFAULT_DEV_SECRET = "triageops-dev-secret-change-in-prod-2026"


@dataclass(frozen=True)
class Settings:
    env: str
    jwt_secret_key: str
    jwt_expire_seconds: int
    db_path: str
    cors_origins: list[str]
    ai_provider: str
    ai_base_url: str
    ai_model: str
    ai_api_key: str | None
    ai_timeout_seconds: float
    rate_limit_auth_per_min: int


def load_settings() -> Settings:
    env = os.getenv("ENV", "development").lower()
    secret = os.getenv("JWT_SECRET_KEY", DEFAULT_DEV_SECRET)
    if env == "production" and (secret == DEFAULT_DEV_SECRET or len(secret) < 32):
        raise RuntimeError(
            "Unsafe production configuration: JWT_SECRET_KEY must be set to a strong secret (>=32 chars) when ENV=production."
        )

    origins_raw = os.getenv("CORS_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000")
    cors_origins = [o.strip() for o in origins_raw.split(",") if o.strip()]

    return Settings(
        env=env,
        jwt_secret_key=secret,
        jwt_expire_seconds=int(os.getenv("JWT_EXPIRE_SECONDS", "28800")),
        db_path=os.getenv("TRIAGEOPS_DB_PATH", "triageops.db"),
        cors_origins=cors_origins,
        ai_provider=os.getenv("AI_PROVIDER", "deterministic").lower(),
        ai_base_url=os.getenv("AI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
        ai_model=os.getenv("AI_MODEL", "gpt-4o-mini"),
        ai_api_key=os.getenv("AI_API_KEY"),
        ai_timeout_seconds=float(os.getenv("AI_TIMEOUT_SECONDS", "8.0")),
        rate_limit_auth_per_min=int(os.getenv("RATE_LIMIT_AUTH_PER_MIN", "30")),
    )


settings = load_settings()
