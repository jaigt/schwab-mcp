# Schwab MCP Server — Build Plan

A thin MCP server (Python + FastMCP) wrapping `schwab-py` so Claude can read your Schwab portfolio. Read-only for v1, covering both account data and market data. Market data is intentionally in scope so you can run a real head-to-head against your friend's financial MCP and codify when to use which (Phase 6).

**Sequencing logic:** Registration has a 1–3 day approval wait, so start it first and do everything that doesn't depend on it while you wait. Auth is the gate — nothing downstream is testable until `token.json` exists. Prove one tool end-to-end before building the rest.

---

## Phase 0 — Kick off registration (do this first, today)

> Why now: manual approval takes 1–3 business days. Start the clock immediately.

- [ ] Create a **Developer Portal account** at developer.schwab.com/register (separate from your brokerage login)
- [ ] Create a new app: Dashboard → Apps → Create App
- [ ] Request **both** API products: "Accounts and Trading Production" and "Market Data Production"
- [ ] Set callback URL to `https://127.0.0.1:8182` (HTTPS required; must match exactly later — watch the trailing slash)
- [ ] Accept terms and submit
- [ ] Read the developer agreement while you're here, to confirm personal-use terms
- [ ] Save your **App Key** (consumer key) and **Secret** somewhere safe (you'll move these to `.env` later)

**Gate:** App status reads **"Ready for Use"** (not "Approved – Pending," not "Active"). Don't start Phase 2 until you see this exact status.

---

## Phase 1 — Project scaffold (while waiting for approval)

> Why now: none of this needs the API, so do it during the wait.

- [ ] Create project directory + initialize git
- [ ] Make sure Python is installed via Homebrew: `brew install python`
- [ ] Create and activate a virtual environment: `python3 -m venv .venv` then `source .venv/bin/activate`
- [ ] Install deps **inside the activated venv**: `pip install mcp schwab-py python-dotenv` (the venv isolates this from Homebrew, so no PEP 668 "externally-managed-environment" error — brew manages the interpreter, pip manages your libraries)
- [ ] Create `.gitignore` with `token.json` and `.env` (both are live credentials — never commit)
- [ ] Create `.env` with placeholders: `SCHWAB_APP_KEY`, `SCHWAB_APP_SECRET`, `SCHWAB_CALLBACK_URL`, `SCHWAB_TOKEN_PATH`
- [ ] Skim the schwab-py authentication docs so the OAuth flow isn't a surprise
- [ ] Sketch your intended tool list on paper (names + one-line purpose each)

> Version control: commit `.gitignore` (and a README) **first**, before any code — that way secrets can never enter git history. Once `token.json` or `.env` is committed even once, it's in history forever even if you delete it later. Pick a license when you create the repo (MIT is the natural fit — permissive, keeps your name on the code, matches the schwab-py ecosystem). Keep the license (`LICENSE`) separate from the "not affiliated with Schwab" disclaimer (README) — they do different jobs.

**Gate:** Clean project skeleton, dependencies installed, secrets structure in place.

---

## Phase 2 — Auth bootstrap (once app is "Ready for Use")

> Why now: this is the gate. The bootstrap is a standalone script, deliberately NOT part of the server.

- [ ] Write a standalone `bootstrap_auth.py` using schwab-py's login flow (the one that opens a browser)
- [ ] Run it; log in with your **brokerage** credentials; select the account(s) to expose
- [ ] Confirm `token.json` was written to your `SCHWAB_TOKEN_PATH`
- [ ] Sanity-test raw schwab-py: load the client from the token and pull account numbers / positions in a scratch script
- [ ] Confirm you can see real data before touching MCP at all

**Gate:** A scratch script using the saved token returns your real positions. Auth pain is now behind you.

---

## Phase 3 — Minimal MCP server, one tool

> Why now: prove the entire Claude → server → schwab-py → Schwab loop with the smallest possible surface.

- [ ] Scaffold a FastMCP server (stdio transport)
- [ ] Write the auth/token manager: load the schwab-py client from `token.json`, rely on its auto-refresh
- [ ] Implement exactly one tool: `get_positions` (call schwab-py, return positions)
- [ ] Write a clear docstring for it — that text is what Claude reads as the tool description
- [ ] Register the server with the client that will run it (Claude Desktop's `claude_desktop_config.json`, or a Claude Code project) — point the launch command at the venv's Python (absolute path to `.venv/bin/python`), not bare `python`, or it'll start without `schwab-py` available
- [ ] Restart the client; ask it to show your positions; confirm it round-trips

**Gate:** You ask Claude "what's in my portfolio" and it answers with real Schwab data.

---

## Phase 4 — Expand the tool surface

> Why now: with the pattern proven, the rest is mostly repetition.

**Account tools (Accounts & Trading):**
- [ ] `list_accounts`
- [ ] `get_balances`
- [ ] `get_transactions`

**Market data tools (Market Data product):**
- [ ] `get_quote` (single + multiple symbols)
- [ ] `get_price_history` (OHLCV bars)
- [ ] `get_option_chain` (optional, but a Schwab strength worth having for the comparison)

**For every tool:**
- [ ] Normalize schwab-py's nested JSON into a lean, well-named dict (symbol, quantity, market value, cost basis, day change — only what Claude needs)
- [ ] Write a tight docstring

**Gate:** Claude can answer portfolio, balance, quote, price-history, and transaction questions cleanly.

---

## Phase 5 — Hardening

> Why now: make the weekly token expiry a known ritual instead of a mysterious failure.

- [ ] Add a `get_auth_status` tool so you can ask Claude whether the token is healthy
- [ ] Detect the expired-refresh-token error and surface a readable message ("re-run bootstrap_auth.py")
- [ ] Handle rate limits (HTTP 429 → back off ~60s)
- [ ] Add basic logging
- [ ] Write a short README, including the weekly re-auth step

**Gate:** When the 7-day token expires, you get a clear, actionable message — not a cryptic hang.

---

## Phase 6 — Compare against your friend's MCP, then codify routing

> Why now: the two MCPs only really overlap on quotes + price history; everything else is complementary. Run a real head-to-head, then write the rules from results — don't guess them up front.

**Set up a shared querying workspace (Claude Code project folder):**
- [ ] Create a dedicated folder (e.g. `finance-workspace/`)
- [ ] Register BOTH MCP servers at project scope: `claude mcp add --scope project ...` (writes `.mcp.json` at the root, which you can commit). On Windows, wrap the launch command with `cmd /c` and use absolute paths.
- [ ] Run `/init` to create a `CLAUDE.md` at the root — this is auto-loaded every session and is where routing rules will live
- [ ] Leave routing rules as TBD placeholders for now — you fill them in from results
- [ ] Tool Search (on by default) keeps the context cost of running two servers low

**Run the head-to-head (during market hours for the freshness tests):**
- [ ] Same liquid ticker, live quote on both — measure the delay (is the friend's MCP ~15 min behind?)
- [ ] Same quote vs your Schwab position mark — do they match exactly?
- [ ] Same ticker + range, historical OHLCV on both — do bars agree? split/dividend adjustment?
- [ ] Option chain on both (if friend's MCP does options) — which is more authoritative / tradeable?
- [ ] A few "friend's MCP only" probes (analyst ratings, FRED macro, VIX, scanners) to confirm the boundary
- [ ] Note response shape + token cost for each — which is leaner for Claude to reason over?
- [ ] Log every result in a `comparison/test-matrix.md`

**Codify what you learned:**
- [ ] Write the routing rules into `CLAUDE.md` (when Schwab MCP vs friend's MCP)
- [ ] Build any orchestration skills you want (e.g. a portfolio-review skill that pulls Schwab holdings + friend's analytics in one go)

**Routing hypotheses to confirm or kill (test, don't assume):**
- Account-specific (holdings, balances, transactions) → only your Schwab MCP can do these
- Live, account-consistent price / real-time P&L / option chains → likely your Schwab MCP
- Analytics, macro, ratings, news, screening, multi-ticker research → likely your friend's MCP
- Plain quote / price history with no account-consistency need → either; pick a default to conserve Schwab rate limits

**Gate:** `CLAUDE.md` has routing rules you actually derived from testing, and Claude picks the right MCP without you naming it.

---

## Phase 7 — Deferred decisions (not now)

> Deliberately out of scope for v1. Revisit only if you actually want them.

- [ ] Trading tools (`place_order`) — a separate project with confirmation flows; never slip into v1
- [ ] HTTP/SSE transport — only if you want it running as a remote service
- [ ] Portfolio analytics inside the server — resist; let Claude reason over clean data instead

---

### The weekly ritual (keep this in mind)

The Schwab refresh token is hard-capped at 7 days. About once a week you'll re-run `bootstrap_auth.py` and do the browser login again. This is expected Schwab behavior, not a bug — design around it rather than fighting it.
