from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = ""
    manus_worker_token: str = ""

    # Per-user JWT & optional OIDC/OAuth settings
    jwt_secret: str = ""
    jwt_issuer: str = "digitwin"
    jwt_audience: str = "digitwin-clients"
    jwt_access_ttl_seconds: int = 900
    jwt_refresh_ttl_days: int = 30
    oidc_jwks_url: str = ""
    oidc_issuer: str = ""
    oidc_audience: str = ""

    # Dedicated connect-time IP-pinning egress proxy (DNS rebinding defense)
    egress_proxy_url: str = ""
    egress_proxy_token: str = ""
    allow_private_urls: bool = False

    # External action connectors
    dry_run_connectors: bool = True
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_ssl: bool = False
    webhook_signing_secret: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_access_token: str = ""
    google_calendar_access_token: str = ""

    # Stuck-task reaper
    stale_task_timeout_minutes: int = 15

    # LLM settings
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"

    allowed_origins: str = "http://localhost:3000"
    port: int = 8080
    log_level: str = "INFO"

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


settings = Settings()
