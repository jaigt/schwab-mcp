"""Token/client manager: load the schwab-py client and make resilient calls.

Responsibilities:
  * Load the client from token.json (schwab-py auto-refreshes the 30-min access
    token using the 7-day refresh token).
  * Translate the weekly refresh-token expiry into a readable, actionable error
    instead of a cryptic stack trace.
  * Handle HTTP 429 rate limits with a bounded back-off + retry.
  * Read token health for get_auth_status without needing a network call.
"""

import datetime
import json
import logging
import time

from .config import config

log = logging.getLogger("schwab_mcp.client")

REAUTH_MESSAGE = (
    "Schwab authentication has expired. The refresh token is capped at 7 days. "
    "Re-run `python bootstrap_auth.py` from the project root to log in again, "
    "then retry."
)

# Substrings that indicate the refresh token (not just the access token) is dead.
_AUTH_EXPIRY_MARKERS = (
    "invalid_grant",
    "refresh",
    "unsupported_token_type",
    "token_expired",
    "expired",
)


class AuthExpiredError(RuntimeError):
    """Raised when re-authentication via bootstrap_auth.py is required."""


def _looks_like_auth_expiry(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(marker in text for marker in _AUTH_EXPIRY_MARKERS)


class ClientManager:
    """Lazily constructs and caches the schwab-py client."""

    def __init__(self) -> None:
        self._client = None

    def client(self):
        if self._client is None:
            config.validate()
            if not config.token_path.exists():
                raise AuthExpiredError(
                    f"No token file at {config.token_path}. "
                    "Run `python bootstrap_auth.py` to create it."
                )
            # Imported lazily so importing this module never touches the network.
            from schwab.auth import client_from_token_file

            self._client = client_from_token_file(
                str(config.token_path), config.app_key, config.app_secret
            )
        return self._client

    def call(self, method_name: str, *args, **kwargs):
        """Invoke a schwab-py client method and return parsed JSON.

        Retries on 429 with back-off; converts auth-expiry into AuthExpiredError.
        """
        client = self.client()
        method = getattr(client, method_name)

        for attempt in range(1, config.max_retries + 1):
            try:
                resp = method(*args, **kwargs)
            except AuthExpiredError:
                raise
            except Exception as exc:  # noqa: BLE001 - translate auth failures
                if _looks_like_auth_expiry(exc):
                    raise AuthExpiredError(REAUTH_MESSAGE) from exc
                raise

            status = resp.status_code

            if status == 429:
                if attempt < config.max_retries:
                    log.warning(
                        "Rate limited (429) on %s; backing off %ss (attempt %d/%d)",
                        method_name,
                        config.backoff_seconds,
                        attempt,
                        config.max_retries,
                    )
                    time.sleep(config.backoff_seconds)
                    continue
                raise RuntimeError(
                    f"Schwab rate limit (429) on {method_name} persisted after "
                    f"{config.max_retries} attempts. Wait a minute and retry."
                )

            if status in (401, 403):
                raise AuthExpiredError(REAUTH_MESSAGE)

            if status >= 400:
                raise RuntimeError(
                    f"Schwab API error {status} on {method_name}: {resp.text[:300]}"
                )

            if not resp.text:
                return None
            return resp.json()

        # Unreachable, but keeps type-checkers happy.
        raise RuntimeError(f"Exhausted retries calling {method_name}")

    def auth_status(self) -> dict:
        """Token health derived from the token file (no network call)."""
        if not config.token_path.exists():
            return {
                "healthy": False,
                "message": (
                    f"No token file at {config.token_path}. "
                    "Run `python bootstrap_auth.py`."
                ),
            }

        with open(config.token_path) as fh:
            data = json.load(fh)

        now = time.time()
        created = data.get("creation_timestamp", 0)
        access_expires_at = data.get("token", {}).get("expires_at", 0)
        # Schwab caps the refresh token at 7 days from creation.
        refresh_expires_at = created + 7 * 86400

        def iso(ts: float) -> str:
            return datetime.datetime.fromtimestamp(
                ts, tz=datetime.timezone.utc
            ).isoformat()

        refresh_valid = now < refresh_expires_at
        hours_left = round((refresh_expires_at - now) / 3600, 1)

        return {
            "healthy": refresh_valid,
            "access_token_expires_in_sec": int(access_expires_at - now),
            "refresh_token_expires_at": iso(refresh_expires_at),
            "refresh_token_expires_in_hours": hours_left,
            "refresh_token_valid": refresh_valid,
            "message": (
                "Token healthy."
                if refresh_valid
                else REAUTH_MESSAGE
            ),
        }


manager = ClientManager()
