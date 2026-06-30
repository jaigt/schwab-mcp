# schwab-mcp

A Model-Context Protocol (MCP) server to connect your Schwab portfolio to an AI agent.

Read-only access to both your Schwab **account data** (positions, balances,
transactions, orders) and **market data** (quotes, price history, fundamentals,
movers, market hours). No trading — see "Scope" below.

> **Disclaimer:** This is an unofficial tool, which uses Charles Schwab's
> developer API. This project is not affiliated with or endorsed by Charles
> Schwab/The Charles Schwab Corporation in any way.

## Tools

**Account (read-only):**

| Tool | Description | Default account |
|------|-------------|-----------------|
| `list_accounts` | All linked accounts: nickname, type, total value | — |
| `get_positions` | Holdings per account | all |
| `get_balances` | Cash, buying power, liquidation value | all |
| `get_transactions` | Transaction history (≤60 days) | **primary** |
| `get_orders` | Recent & open orders | all |

**Market data:**

| Tool | Description |
|------|-------------|
| `get_quotes` | Live quote(s) for one or more symbols |
| `get_price_history` | OHLCV candles (minute → weekly) |
| `get_fundamentals` | P/E, EPS, dividend, market cap, etc. |
| `search_instruments` | Resolve/search symbols by ticker or name |
| `get_movers` | Top movers for an index ($SPX, $DJI, $COMPX, …) |
| `get_market_hours` | Whether a market is open + today's hours |

**Utility:** `get_auth_status` — token health and time until re-auth.

### Account selector

Account-scoped tools accept an `account` argument: a **nickname** (`"Roth IRA"`),
**trailing account-number digits** (`"123"`), or `"all"`. Account hashes and full
numbers are never exposed.

## Request a Schwab developer app

Before anything else you need API credentials (an **app key** and **app secret**)
from Schwab's developer portal. This is a separate account from your brokerage
login, and app approval is **manual** — budget a few days.

1. **Create a developer account** at [developer.schwab.com](https://developer.schwab.com/).
   This login is distinct from the one you use for your Schwab brokerage accounts.
   When prompted for a profile, choose **Individual Developer**.

2. **Create an app:** Dashboard → **Apps** → **Create App**.

3. **Select the API product.** For this server, choose **Accounts and Trading
   Production** — it grants access to both account data and market data. (You can
   also select **Market Data Production**, but Accounts and Trading covers
   everything this server uses.) Despite the "Trading" name, this server only ever
   makes read-only calls.

4. **Set the order limit** if asked — `120` is a fine default.

5. **Enter an app name and description**, then set the **Callback URL** to:

   ```
   https://127.0.0.1:8182
   ```

   It must be HTTPS and match what you put in `.env` **exactly** — scheme, host,
   port, and no trailing slash. `https://127.0.0.1:8182` is the recommended value
   for local use and is what the bootstrap script below expects.

6. **Submit and wait for approval.** The app first shows up as **"Approved -
   Pending"** — don't be fooled, it is *not* usable yet. Wait until the status
   becomes **"Ready For Use"** (typically 1–3 business days).

7. **Copy your credentials.** Once the app is ready, open it in the dashboard and
   copy the **App Key** (consumer key) and **App Secret**. You'll paste these into
   `.env` in the next step. Treat the secret like a password.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Create `.env` in the project root (gitignored):

```
SCHWAB_APP_KEY=your_app_key
SCHWAB_APP_SECRET=your_app_secret
SCHWAB_CALLBACK_URL=https://127.0.0.1:8182
SCHWAB_TOKEN_PATH=token.json
```

The callback URL must match what's registered in the Schwab developer portal
exactly (scheme, host, port, no trailing slash).

## Authenticate

```bash
python bootstrap_auth.py
```

This opens a browser, you log in with your **brokerage** credentials, and a
`token.json` is written. Your browser will warn about a self-signed certificate
on the `https://127.0.0.1:8182` redirect — that's expected (schwab-py runs a
local HTTPS server to catch the OAuth callback); proceed past it.

## Run / register with Claude

Register at project scope (writes `.mcp.json`, safe to commit):

```bash
claude mcp add --scope project schwab -- /Users/yourusername/Code/schwab-mcp/.venv/bin/schwab-mcp
```

Or add to `claude_desktop_config.json` / `.mcp.json` manually:

```json
{
  "mcpServers": {
    "schwab": {
      "command": "/Users/yourusername/Code/schwab-mcp/.venv/bin/schwab-mcp"
    }
  }
}
```

The entry point resolves `.env` and `token.json` relative to the project, so it
works regardless of the launching process's working directory. Ask `get_auth_status`
any time to check token health.

## The weekly ritual ⚠️

Schwab's **refresh token is hard-capped at 7 days.** About once a week, calls
will start failing with an authentication error. When that happens (or proactively,
when `get_auth_status` shows the refresh token nearing expiry), just re-run:

```bash
python bootstrap_auth.py
```

and do the browser login again. This is expected Schwab behavior, not a bug. The
server surfaces a clear "re-run bootstrap_auth.py" message rather than hanging when
the token expires.

## Scope

Read-only by design. Trading (`place_order` etc.), streaming, and options chains
are intentionally **out of scope** for this version.
