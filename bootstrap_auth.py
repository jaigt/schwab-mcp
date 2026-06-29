"""Standalone OAuth bootstrap for the Schwab MCP server.

Run this once (and again ~weekly when the refresh token expires) to produce
token.json. It is deliberately NOT part of the MCP server: the server only ever
loads an existing token, it never logs in.

    python bootstrap_auth.py

It opens a browser to Schwab's login, runs a tiny local HTTPS server on the
callback URL to catch the redirect, then writes the token to SCHWAB_TOKEN_PATH.
"""

import os
import sys

from dotenv import load_dotenv
from schwab.auth import client_from_login_flow

load_dotenv()

APP_KEY = os.environ.get("SCHWAB_APP_KEY")
APP_SECRET = os.environ.get("SCHWAB_APP_SECRET")
CALLBACK_URL = os.environ.get("SCHWAB_CALLBACK_URL")
TOKEN_PATH = os.environ.get("SCHWAB_TOKEN_PATH", "token.json")


def main() -> int:
    missing = [
        name
        for name, value in (
            ("SCHWAB_APP_KEY", APP_KEY),
            ("SCHWAB_APP_SECRET", APP_SECRET),
            ("SCHWAB_CALLBACK_URL", CALLBACK_URL),
        )
        if not value
    ]
    if missing:
        print(f"Missing required .env values: {', '.join(missing)}", file=sys.stderr)
        return 1

    print(f"Callback URL: {CALLBACK_URL}")
    print(f"Token will be written to: {TOKEN_PATH}")
    print("A browser window will open. Log in with your *brokerage* credentials,")
    print("then approve the account(s) you want to expose.\n")

    # Opens the browser and blocks on a local HTTPS server at CALLBACK_URL until
    # Schwab redirects back. schwab-py handles the token exchange and writes the
    # token file. The returned client auto-refreshes, so the server never logs in.
    client_from_login_flow(
        api_key=APP_KEY,
        app_secret=APP_SECRET,
        callback_url=CALLBACK_URL,
        token_path=TOKEN_PATH,
        # Skip the "Press ENTER" prompt: this runs without an interactive TTY,
        # so the browser is opened immediately instead of waiting on stdin.
        interactive=False,
    )

    print(f"\nSuccess. Token written to {TOKEN_PATH}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
