import json
import os
from pathlib import Path
from typing import List

try:
    from dotenv import load_dotenv  # type: ignore

    _env_path = Path(__file__).resolve().parents[1] / ".env"
    if _env_path.is_file():
        load_dotenv(dotenv_path=_env_path, override=False)
except Exception:
    pass


_DEV_FALLBACK_SECRET = "smartstock-in-haveri-karnataka-secure-jwt-secret-key-2026"
_DISALLOWED_PRODUCTION_SECRETS = frozenset(
    {
        "",
        _DEV_FALLBACK_SECRET.lower(),
        "smartstock-production-jwt-secret-key-change-in-prod-2026",
        "replace-with-a-secure-random-secret-key-in-production",
        "change-me-in-production",
        "changeme",
        "secret",
        "default",
    }
)
_ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})
_MIN_PRODUCTION_SECRET_LENGTH = 32
_LOCAL_DEV_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
)


def normalize_database_url(raw: str) -> str:
    cleaned = (raw or "sqlite:///./smartstock.db").strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://"):]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://"):]
    return cleaned


def _resolve_database_url() -> str:
    raw = (
        os.getenv("DATABASE_URL")
        or os.getenv("POSTGRES_URL")
        or "sqlite:///./smartstock.db"
    )
    return normalize_database_url(raw)


def resolve_migration_database_url() -> str:
    raw = (
        os.getenv("ALEMBIC_DATABASE_URL")
        or os.getenv("DATABASE_URL_UNPOOLED")
        or os.getenv("POSTGRES_URL_NON_POOLING")
        or os.getenv("DATABASE_URL")
        or os.getenv("POSTGRES_URL")
        or "sqlite:///./smartstock.db"
    )
    return normalize_database_url(raw)


def resolve_environment() -> str:
    explicit = os.getenv("ENVIRONMENT")
    if explicit and explicit.strip():
        return explicit.strip().lower()
    vercel_env = (os.getenv("VERCEL_ENV") or "").strip().lower()
    if vercel_env == "production":
        return "production"
    if vercel_env == "preview":
        return "staging"
    return "development"


def resolve_secret_key(env_name: str | None = None) -> str:
    active_env = env_name or resolve_environment()
    raw = (os.getenv("SECRET_KEY") or "").strip()
    if active_env in ("production", "staging"):
        return raw
    return raw or _DEV_FALLBACK_SECRET


def resolve_jwt_algorithm() -> str:
    return (os.getenv("ALGORITHM") or "HS256").strip()


def resolve_access_token_expire_minutes() -> int:
    raw = (os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES") or "30").strip()
    try:
        minutes = int(raw)
    except ValueError as exc:
        raise RuntimeError("Invalid ACCESS_TOKEN_EXPIRE_MINUTES: must be a positive integer.") from exc
    if minutes <= 0 or minutes > 10080:
        raise RuntimeError("Invalid ACCESS_TOKEN_EXPIRE_MINUTES: must be between 1 and 10080 minutes.")
    return minutes


def resolve_refresh_token_expire_days() -> int:
    raw = (os.getenv("REFRESH_TOKEN_EXPIRE_DAYS") or "7").strip()
    try:
        days = int(raw)
    except ValueError as exc:
        raise RuntimeError("Invalid REFRESH_TOKEN_EXPIRE_DAYS: must be a positive integer.") from exc
    if days <= 0 or days > 90:
        raise RuntimeError("Invalid REFRESH_TOKEN_EXPIRE_DAYS: must be between 1 and 90 days.")
    return days


def _parse_cors_origins(raw: str) -> List[str]:
    text = (raw or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Invalid CORS_ORIGINS JSON array syntax.") from exc
        if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
            raise RuntimeError("Invalid CORS_ORIGINS: JSON value must be an array of origin strings.")
        candidates = parsed
    else:
        candidates = text.split(",")

    cleaned_list: List[str] = []
    for item in candidates:
        cleaned = item.strip().rstrip("/")
        if cleaned and cleaned not in cleaned_list:
            cleaned_list.append(cleaned)
    return cleaned_list


def _build_cors_origins(env_name: str | None = None) -> List[str]:
    active_env = env_name or resolve_environment()
    origins: List[str] = []
    if active_env not in ("production", "staging"):
        origins.extend(_LOCAL_DEV_CORS_ORIGINS)

    extra_raw = os.getenv("CORS_ORIGINS", "")
    for cleaned in _parse_cors_origins(extra_raw):
        if cleaned not in origins:
            origins.append(cleaned)

    for host_var in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
        host = os.getenv(host_var, "").strip()
        if host:
            origin = host if host.startswith(("http://", "https://")) else f"https://{host}"
            origin = origin.rstrip("/")
            if origin not in origins:
                origins.append(origin)
    return origins


def validate_runtime_security(check_cors: bool = True) -> None:
    """Fail-closed validation for JWT secrets, algorithm, and production CORS settings.

    Error messages intentionally name only configuration keys—never secret values or URLs.
    """
    active_env = resolve_environment()
    secret = resolve_secret_key(active_env)
    algorithm = resolve_jwt_algorithm()
    _ = resolve_access_token_expire_minutes()

    if algorithm not in _ALLOWED_JWT_ALGORITHMS:
        raise RuntimeError("Invalid ALGORITHM configuration: unsupported JWT signing algorithm.")

    if active_env in ("production", "staging"):
        if not secret:
            raise RuntimeError(
                f"Missing required SECRET_KEY configuration for '{active_env}' environment."
            )
        lowered = secret.lower()
        if (
            lowered in _DISALLOWED_PRODUCTION_SECRETS
            or "replace-with-a-secure-random-secret-key" in lowered
            or "change-in-prod" in lowered
        ):
            raise RuntimeError(
                f"Insecure or default SECRET_KEY rejected for '{active_env}' environment."
            )
        if len(secret) < _MIN_PRODUCTION_SECRET_LENGTH:
            raise RuntimeError(
                f"Weak SECRET_KEY rejected for '{active_env}' environment: minimum 32 characters required."
            )

    if check_cors:
        cors_origins = _build_cors_origins(active_env)
        if active_env in ("production", "staging") and "*" in cors_origins:
            raise RuntimeError(
                f"Wildcard '*' in CORS_ORIGINS is prohibited with credentials in '{active_env}' environment."
            )


class Settings:
    PROJECT_NAME: str = "SmartStock Retail Platform"
    VERSION: str = "1.0.0"
    ENVIRONMENT: str = resolve_environment()
    API_V1_STR: str = "/api/v1"
    IS_SERVERLESS: bool = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))

    # Security
    SECRET_KEY: str = resolve_secret_key()
    ALGORITHM: str = resolve_jwt_algorithm()
    ACCESS_TOKEN_EXPIRE_MINUTES: int = resolve_access_token_expire_minutes()
    REFRESH_TOKEN_EXPIRE_DAYS: int = resolve_refresh_token_expire_days()
    REFRESH_COOKIE_NAME: str = "smartstock_refresh_token"

    # Database
    DATABASE_URL: str = _resolve_database_url()

    # Regional Defaults (Karnataka, India)
    DEFAULT_TIMEZONE: str = "Asia/Kolkata"
    DEFAULT_CURRENCY: str = "INR"
    DEFAULT_LOCALE: str = "kn-IN"

    # SmartStock AI Ultra Configuration (Optional External LLM Providers)
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    OPENAI_BASE_URL: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    OPENAI_FAST_MODEL: str = os.getenv("OPENAI_FAST_MODEL", "gpt-4o-mini")
    OPENAI_REASONING_MODEL: str = os.getenv("OPENAI_REASONING_MODEL", "gpt-4o")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "") or os.getenv("GOOGLE_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    GEMINI_FAST_MODEL: str = os.getenv("GEMINI_FAST_MODEL", os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
    GEMINI_REASONING_MODEL: str = os.getenv("GEMINI_REASONING_MODEL", "gemini-2.5-pro")
    GEMINI_LITE_MODEL: str = os.getenv("GEMINI_LITE_MODEL", "gemini-2.5-flash-lite")
    AI_PROACTIVE_SCAN_INTERVAL_SEC: int = int(os.getenv("AI_PROACTIVE_SCAN_INTERVAL_SEC", "900"))
    AI_ENABLE_BACKGROUND_MONITOR: bool = (
        os.getenv(
            "AI_ENABLE_BACKGROUND_MONITOR",
            "false" if bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV")) else "true",
        ).lower()
        == "true"
    )

    # CORS
    BACKEND_CORS_ORIGINS: List[str] = _build_cors_origins()


settings = Settings()
