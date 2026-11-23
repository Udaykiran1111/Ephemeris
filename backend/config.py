import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

# Load backend/.env first (has JWT_SECRET, GROQ_API_KEY etc.),
# then fall back to project-root .env for any vars not set there.
_backend_env = Path(__file__).parent / ".env"
load_dotenv(_backend_env, override=False)
load_dotenv(override=False)  # project root .env (DATABASE_URL etc.)



DEV_JWT_SECRET = "dev-secret-change-me"
DEV_JWT_FLAG = "EPHEMERIS_ALLOW_DEV_JWT_SECRET"
# Values that must never sign production tokens.
_PLACEHOLDER_SECRETS = {DEV_JWT_SECRET, "changeme", "change-me", "secret", "jwt_secret"}


class JwtSecretError(RuntimeError):
    """JWT_SECRET is unset or a placeholder and the dev flag is not set."""


def dev_jwt_allowed() -> bool:
    return os.environ.get(DEV_JWT_FLAG, "").strip().lower() in ("1", "true", "yes")


def resolve_jwt_secret() -> str:
    """Return the JWT signing secret or raise JwtSecretError.

    Unset/empty/placeholder secrets are refused unless EPHEMERIS_ALLOW_DEV_JWT_SECRET=1,
    in which case the well-known dev secret is used (local development only).
    """
    secret = os.environ.get("JWT_SECRET", "").strip()
    if secret and secret.lower() not in _PLACEHOLDER_SECRETS:
        return secret
    if dev_jwt_allowed():
        return secret or DEV_JWT_SECRET
    raise JwtSecretError(
        "JWT_SECRET is unset or a placeholder. Set a strong JWT_SECRET, or set "
        f"{DEV_JWT_FLAG}=1 for local development only."
    )


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str
    llm_provider: str
    gemini_api_key: str
    groq_api_key: str
    anthropic_api_key: str
    brevo_api_key: str


def _jwt_secret_or_empty() -> str:
    try:
        return resolve_jwt_secret()
    except JwtSecretError:
        return ""


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ["DATABASE_URL"],
        # Empty when unusable; never silently falls back to a shared default.
        # Startup (backend.main) and token signing/verification call resolve_jwt_secret().
        jwt_secret=_jwt_secret_or_empty(),
        llm_provider=os.environ.get("LLM_PROVIDER", "gemini"),
        gemini_api_key=os.environ.get("GEMINI_API_KEY", ""),
        groq_api_key=os.environ.get("GROQ_API_KEY", ""),
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
        brevo_api_key=os.environ.get("BREVO_API_KEY", ""),
    )
