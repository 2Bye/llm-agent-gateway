"""Application configuration via environment variables."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # ── Server ─────────────────────────────────────────────────────────
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False

    # ── Auth ───────────────────────────────────────────────────────────
    jwt_secret: str = "super-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_seconds: int = 3600
    admin_api_key: str = "admin-key-12345"
    user_api_key: str = "user-key-67890"

    # ── Balancing ──────────────────────────────────────────────────────
    default_strategy: str = "health_aware"
    circuit_breaker_threshold: int = 3       # consecutive errors to mark unhealthy
    circuit_breaker_cooldown: float = 30.0   # seconds before retrying unhealthy provider
    latency_ewma_alpha: float = 0.3          # EWMA smoothing factor

    # ── OpenTelemetry ──────────────────────────────────────────────────
    otel_service_name: str = "agent-platform-gateway"
    otel_exporter_endpoint: str = "http://localhost:4318"
    enable_otel: bool = False  # set True when OTel collector is available

    # ── MLflow ─────────────────────────────────────────────────────────
    mlflow_tracking_uri: str = "http://localhost:5000"
    enable_mlflow: bool = False

    # ── Guardrails ─────────────────────────────────────────────────────
    enable_guardrails: bool = True
    max_input_tokens: int = 4096

    model_config = {"env_prefix": "PLATFORM_"}


settings = Settings()
