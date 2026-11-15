import os
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    environment: str = Field(default="development")
    port: int = Field(default=8000)
    debug: bool = Field(default=True)

    # Base de données PostgreSQL (Supabase SD-DEV, chargée depuis .env / variables d'environnement)
    database_url: str = Field(default="")
    database_ssl_ca_file: str = Field(default="")
    database_ssl_ca_pem: str = Field(default="")

    # Supabase Infrastructure
    supabase_url: str = Field(default="https://ryvmacsmfvllhgbqbnkb.supabase.co")
    supabase_anon_key: str = Field(default="")
    supabase_service_role_key: str = Field(default="")
    supabase_jwt_secret: str = Field(default="")

    # Moteurs IA (SD AI Gateway)
    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-3.8-flash")

    @field_validator("gemini_model", mode="before")
    @classmethod
    def ensure_gemini_3_8(cls, v: str) -> str:
        if not v or "3.6" in str(v):
            return "gemini-3.8-flash"
        return str(v)
    openai_api_key: str = Field(default="")
    anthropic_api_key: str = Field(default="")
    xai_api_key: str = Field(default="")
    openrouter_api_key: str = Field(default="")
    deepseek_api_key: str = Field(default="")

    # Monétisation & Billing Stripe
    stripe_secret_key: str = Field(default="")
    stripe_webhook_secret: str = Field(default="")

    # CORS
    cors_origins: List[str] = Field(
        default=[
            "http://localhost:3000",
            "http://localhost:8000",
            "http://localhost:8080",
            "http://127.0.0.1:3000",
            "http://127.0.0.1:8000",
            "https://sd-chat-admin.web.app",
            "https://sd-chat-ai-backend.onrender.com",
        ]
    )

    # SD ID (SD-ACCOUNT) — OAuth 2.1 / OIDC (DEV / Preview)
    sd_id_issuer: str = Field(default="https://account.sd-studios.com")
    sd_id_client_id: str = Field(default="sd_chat_ai")
    sd_id_client_secret: str = Field(default="")
    sd_id_jwks_cache_ttl: int = Field(default=3600)
    sd_id_allowed_redirect_uris: List[str] = Field(
        default=[
            "sdchat://auth/callback",
            "http://localhost:8000/api/v1/auth/sd-id/web/callback",
            "http://127.0.0.1:8000/api/v1/auth/sd-id/web/callback",
            "http://localhost:3000/api/v1/auth/sd-id/web/callback",
            "http://localhost:8080/api/v1/auth/sd-id/web/callback",
            "https://sd-chat-ai-backend.onrender.com/api/v1/auth/sd-id/web/callback",
        ]
    )
    sd_chat_session_cookie_name: str = Field(default="sd_chat_session")
    sd_chat_csrf_cookie_name: str = Field(default="sd_chat_csrf")
    sd_id_tx_cookie_name: str = Field(default="sd_chat_sd_id_tx")


settings = Settings()
