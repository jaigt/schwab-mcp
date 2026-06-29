"""Configuration: load env, resolve paths, expose tunables.

All secrets live in .env (gitignored). Paths resolve relative to the project
root so the server works regardless of the launching process's cwd.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load .env from the project root explicitly; the MCP client may launch us from
# any working directory.
load_dotenv(PROJECT_ROOT / ".env")


class Config:
    def __init__(self) -> None:
        self.app_key = os.environ.get("SCHWAB_APP_KEY")
        self.app_secret = os.environ.get("SCHWAB_APP_SECRET")

        token_path = os.environ.get("SCHWAB_TOKEN_PATH", "token.json")
        self.token_path = (
            Path(token_path)
            if os.path.isabs(token_path)
            else PROJECT_ROOT / token_path
        )

        # Rate-limit handling: on HTTP 429, back off this long and retry, up to
        # this many total attempts.
        self.max_retries = int(os.environ.get("SCHWAB_MAX_RETRIES", "3"))
        self.backoff_seconds = float(os.environ.get("SCHWAB_BACKOFF_SECONDS", "60"))

    def validate(self) -> None:
        missing = [
            name
            for name, value in (
                ("SCHWAB_APP_KEY", self.app_key),
                ("SCHWAB_APP_SECRET", self.app_secret),
            )
            if not value
        ]
        if missing:
            raise RuntimeError(
                "Missing required .env values: " + ", ".join(missing)
            )


config = Config()
