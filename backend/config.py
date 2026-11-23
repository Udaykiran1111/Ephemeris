import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

# Load backend/.env first (has JWT_SECRET, GROQ_API_KEY etc.),
# then fall back to project-root .env for any vars not set there.
_backend_env = Path(__file__).parent / ".env"
load_dotenv(_backend_env, override=False)
load_dotenv(override=False)  # project root .env (DATABASE_URL etc.)



@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str
    llm_provider: str
    gemini_api_key: str
    groq_api_key: str
    anthropic_api_key: str
    brevo_api_key: str


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ["DATABASE_URL"],
        jwt_secret=os.environ.get("JWT_SECRET", "dev-secret-change-me"),
        llm_provider=os.environ.get("LLM_PROVIDER", "gemini"),
        gemini_api_key=os.environ.get("GEMINI_API_KEY", ""),
        groq_api_key=os.environ.get("GROQ_API_KEY", ""),
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
        brevo_api_key=os.environ.get("BREVO_API_KEY", ""),
    )
