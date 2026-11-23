import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    database_url: str
    # Space-Track is optional -- CelesTrak alone is sufficient and needs no login.
    # Space-Track offers more complete/faster-updated data if you register (free).
    spacetrack_username: str
    spacetrack_password: str
    tle_poll_interval_seconds: int


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ["DATABASE_URL"],
        spacetrack_username=os.environ.get("SPACETRACK_USERNAME", ""),
        spacetrack_password=os.environ.get("SPACETRACK_PASSWORD", ""),
        tle_poll_interval_seconds=int(os.environ.get("TLE_POLL_INTERVAL_SECONDS", "3600")),
    )
