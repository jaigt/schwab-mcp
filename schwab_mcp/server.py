"""FastMCP server exposing read-only Schwab account + market-data tools.

Tool docstrings are the descriptions Claude reads to decide when/how to call
each tool, so they are written for that audience: what it returns, the account
selector, and defaults.

Account selector (account-scoped tools): pass a nickname ("Roth IRA"), trailing
account-number digits ("823"), or "all". Hashes are never exposed.
"""

import datetime
import logging

from schwab.client import Client

from .client import manager
from .normalize import (
    account_summary,
    balances as norm_balances,
    candle as norm_candle,
    fundamental as norm_fundamental,
    instrument as norm_instrument,
    market_hours as norm_market_hours,
    mover as norm_mover,
    order as norm_order,
    position as norm_position,
    quote as norm_quote,
    transaction as norm_transaction,
)
from .registry import registry

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "The 'mcp' package is required. Install with `pip install mcp`."
    ) from exc

log = logging.getLogger("schwab_mcp.server")

mcp = FastMCP("schwab-mcp")


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _split_symbols(symbols) -> list:
    if isinstance(symbols, str):
        return [s.strip().upper() for s in symbols.replace(",", " ").split() if s.strip()]
    return [str(s).strip().upper() for s in symbols if str(s).strip()]


# ==========================================================================
# Account tools
# ==========================================================================

@mcp.tool()
def list_accounts() -> dict:
    """List all linked Schwab accounts with nickname, type, and total value.

    Use this first to discover account names/identifiers. Returns one entry per
    account: friendly label, cash-vs-margin type, total value, cash, and number
    of positions. Account numbers are shown only as trailing digits.
    """
    data = manager.call("get_accounts", fields=Client.Account.Fields.POSITIONS) or []
    summaries = []
    for item in data:
        number = item.get("securitiesAccount", {}).get("accountNumber")
        summaries.append(account_summary(item, registry.label_for(number)))
    return {"accounts": summaries}


@mcp.tool()
def get_positions(account: str | None = None) -> dict:
    """Get current holdings (positions) for one or all accounts.

    Returns symbol, description, quantity, market value, average price, and
    day/open P&L per position, grouped by account.

    account: nickname, trailing digits, or "all". Defaults to all accounts.
    """
    resolved = registry.resolve(account)
    wanted = {a["account_number"] for a in resolved}

    data = manager.call("get_accounts", fields=Client.Account.Fields.POSITIONS) or []
    groups = []
    for item in data:
        sec = item.get("securitiesAccount", {})
        number = sec.get("accountNumber")
        if number not in wanted:
            continue
        groups.append(
            {
                "account": registry.label_for(number),
                "positions": [norm_position(p) for p in sec.get("positions", [])],
            }
        )
    return {"accounts": groups}


@mcp.tool()
def get_balances(account: str | None = None) -> dict:
    """Get balances (cash, buying power, liquidation value) for one or all accounts.

    account: nickname, trailing digits, or "all". Defaults to all accounts.
    """
    resolved = registry.resolve(account)
    wanted = {a["account_number"] for a in resolved}

    data = manager.call("get_accounts") or []
    groups = []
    for item in data:
        number = item.get("securitiesAccount", {}).get("accountNumber")
        if number not in wanted:
            continue
        groups.append(
            {"account": registry.label_for(number), "balances": norm_balances(item)}
        )
    return {"accounts": groups}


@mcp.tool()
def get_transactions(
    account: str | None = None,
    days: int = 30,
    symbol: str | None = None,
) -> dict:
    """Get transaction history for an account (Schwab allows up to 60 days back).

    Returns date, type, net amount, description, and per-item symbol/amount.

    account: nickname or trailing digits. Defaults to the PRIMARY account
             (unlike positions/balances, Schwab has no all-accounts variant,
             so this would otherwise fan out to many calls).
    days: lookback window, clamped to Schwab's 60-day maximum.
    symbol: optional filter to a single symbol.
    """
    days = max(1, min(days, 60))
    accounts = registry.resolve(account) if account else [registry.primary()]
    end = _utcnow()
    start = end - datetime.timedelta(days=days)

    groups = []
    for acct in accounts:
        data = manager.call(
            "get_transactions",
            acct["hash"],
            start_date=start,
            end_date=end,
            symbol=symbol,
        ) or []
        groups.append(
            {
                "account": registry.label(acct),
                "transactions": [norm_transaction(t) for t in data],
            }
        )
    return {"accounts": groups, "window_days": days}


@mcp.tool()
def get_orders(
    account: str | None = None,
    days: int = 60,
    status: str | None = None,
) -> dict:
    """Get recent and open orders across one or all accounts (read-only).

    Returns entered time, status, order type, quantity, filled quantity, price,
    and legs. Useful for "did my order fill?" questions.

    account: nickname, trailing digits, or "all". Defaults to all accounts.
    days: lookback window, clamped to 60 days.
    status: optional filter, e.g. "FILLED", "WORKING", "CANCELED".
    """
    days = max(1, min(days, 60))
    resolved = registry.resolve(account)
    wanted = {a["account_number"] for a in resolved}

    status_enum = None
    if status:
        try:
            status_enum = Client.Order.Status[status.strip().upper()]
        except KeyError:
            valid = ", ".join(s.name for s in Client.Order.Status)
            raise ValueError(f"Unknown status '{status}'. Valid: {valid}")

    end = _utcnow()
    start = end - datetime.timedelta(days=days)
    data = manager.call(
        "get_orders_for_all_linked_accounts",
        from_entered_datetime=start,
        to_entered_datetime=end,
        status=status_enum,
    ) or []

    orders = []
    for o in data:
        number = o.get("accountNumber")
        # accountNumber on orders may be an int; compare as string suffix-safe.
        if number is not None and str(number) not in {str(w) for w in wanted}:
            continue
        orders.append(norm_order(o, registry.label_for(str(number))))
    return {"orders": orders, "window_days": days}


# ==========================================================================
# Market-data tools
# ==========================================================================

@mcp.tool()
def get_quotes(symbols: str) -> dict:
    """Get live quotes for one or more symbols.

    Returns last/bid/ask, net & percent change, volume, day range, 52-week
    range. For mutual funds, `last`/`nav` carry the NAV.

    symbols: a single symbol or several separated by spaces/commas, e.g.
             "AAPL" or "AAPL, MSFT VTI".
    """
    symbol_list = _split_symbols(symbols)
    if not symbol_list:
        raise ValueError("Provide at least one symbol.")
    data = manager.call("get_quotes", symbol_list) or {}

    quotes = []
    errors = data.get("errors")
    for sym in symbol_list:
        body = data.get(sym)
        if body:
            quotes.append(norm_quote(sym, body))
    result = {"quotes": quotes}
    if errors:
        result["errors"] = errors
    return result


@mcp.tool()
def get_price_history(
    symbol: str,
    interval: str = "daily",
    days: int | None = None,
    start: str | None = None,
    end: str | None = None,
    extended_hours: bool = False,
    max_candles: int = 500,
) -> dict:
    """Get historical OHLCV candles for a symbol.

    interval: one of minute, 5min, 10min, 15min, 30min, daily, weekly.
    days: lookback window in days (defaults sensibly per interval).
    start/end: optional ISO dates "YYYY-MM-DD" (override `days`).
    extended_hours: include pre/post-market candles (intraday only).
    max_candles: cap on returned candles (most recent kept) to bound size.
    """
    intervals = {
        "minute": ("get_price_history_every_minute", 10),
        "5min": ("get_price_history_every_five_minutes", 30),
        "10min": ("get_price_history_every_ten_minutes", 60),
        "15min": ("get_price_history_every_fifteen_minutes", 60),
        "30min": ("get_price_history_every_thirty_minutes", 120),
        "daily": ("get_price_history_every_day", 365),
        "weekly": ("get_price_history_every_week", 1825),
    }
    key = interval.strip().lower()
    if key not in intervals:
        raise ValueError(
            f"Unknown interval '{interval}'. Valid: {', '.join(intervals)}"
        )
    method_name, default_days = intervals[key]

    def parse_date(value):
        return datetime.datetime.strptime(value, "%Y-%m-%d").replace(
            tzinfo=datetime.timezone.utc
        )

    end_dt = parse_date(end) if end else _utcnow()
    if start:
        start_dt = parse_date(start)
    else:
        start_dt = end_dt - datetime.timedelta(days=days or default_days)

    data = manager.call(
        method_name,
        symbol.strip().upper(),
        start_datetime=start_dt,
        end_datetime=end_dt,
        need_extended_hours_data=extended_hours,
    ) or {}

    candles = [norm_candle(c) for c in data.get("candles", [])]
    truncated = False
    if len(candles) > max_candles:
        candles = candles[-max_candles:]
        truncated = True

    return {
        "symbol": data.get("symbol", symbol.strip().upper()),
        "interval": key,
        "count": len(candles),
        "truncated": truncated,
        "candles": candles,
    }


@mcp.tool()
def get_fundamentals(symbols: str) -> dict:
    """Get fundamental data for one or more symbols.

    Returns P/E, EPS, dividend yield/amount, market cap, P/B, beta, 52-week
    range, and average volumes.

    symbols: a single symbol or several separated by spaces/commas.
    """
    symbol_list = _split_symbols(symbols)
    if not symbol_list:
        raise ValueError("Provide at least one symbol.")
    data = manager.call(
        "get_instruments",
        symbol_list,
        Client.Instrument.Projection.FUNDAMENTAL,
    ) or {}
    instruments = data.get("instruments", [])
    return {"fundamentals": [norm_fundamental(i) for i in instruments]}


@mcp.tool()
def search_instruments(query: str, by: str = "symbol") -> dict:
    """Search for instruments / resolve a ticker.

    query: a ticker fragment, or a company-name fragment when by="description".
    by: "symbol" (default) to search tickers, or "description" to search names.

    Returns matching symbol, description, asset type, exchange, and CUSIP.
    """
    projection = (
        Client.Instrument.Projection.DESCRIPTION_SEARCH
        if by.strip().lower() in ("description", "desc", "name")
        else Client.Instrument.Projection.SYMBOL_SEARCH
    )
    data = manager.call("get_instruments", query.strip(), projection) or {}
    instruments = data.get("instruments", [])
    return {"results": [norm_instrument(i) for i in instruments]}


@mcp.tool()
def get_movers(index: str = "$SPX", sort_order: str | None = None) -> dict:
    """Get the top movers for an index.

    index: one of $SPX, $DJI, $COMPX, NYSE, NASDAQ, INDEX_ALL, EQUITY_ALL
           (the leading $ is optional).
    sort_order: optional, one of VOLUME, TRADES, PERCENT_CHANGE_UP,
                PERCENT_CHANGE_DOWN.

    Returns up to ten movers with symbol, last, net/percent change, volume.
    """
    needle = index.strip().upper()
    index_enum = None
    for candidate in Client.Movers.Index:
        if needle in (candidate.name, candidate.value, candidate.value.lstrip("$")):
            index_enum = candidate
            break
    if index_enum is None:
        valid = ", ".join(c.value for c in Client.Movers.Index)
        raise ValueError(f"Unknown index '{index}'. Valid: {valid}")

    sort_enum = None
    if sort_order:
        try:
            sort_enum = Client.Movers.SortOrder[sort_order.strip().upper()]
        except KeyError:
            valid = ", ".join(s.name for s in Client.Movers.SortOrder)
            raise ValueError(f"Unknown sort_order '{sort_order}'. Valid: {valid}")

    data = manager.call("get_movers", index_enum, sort_order=sort_enum) or {}
    screeners = data.get("screeners", data if isinstance(data, list) else [])
    return {"index": index_enum.value, "movers": [norm_mover(m) for m in screeners]}


@mcp.tool()
def get_market_hours(markets: str = "equity", date: str | None = None) -> dict:
    """Get trading hours and open/closed status for markets.

    markets: one or more of equity, option, bond, future, forex
             (space/comma separated). Defaults to equity.
    date: optional ISO date "YYYY-MM-DD" (up to one year out). Defaults to today.

    Useful to tell whether a quote is live or from the last close.
    """
    market_list = []
    for raw in markets.replace(",", " ").split():
        try:
            market_list.append(Client.MarketHours.Market[raw.strip().upper()])
        except KeyError:
            valid = ", ".join(m.name.lower() for m in Client.MarketHours.Market)
            raise ValueError(f"Unknown market '{raw}'. Valid: {valid}")

    kwargs = {}
    if date:
        kwargs["date"] = datetime.datetime.strptime(date, "%Y-%m-%d").date()
    data = manager.call("get_market_hours", market_list, **kwargs) or {}
    return {"markets": norm_market_hours(data)}


# ==========================================================================
# Utility
# ==========================================================================

@mcp.tool()
def get_auth_status() -> dict:
    """Check Schwab token health.

    Reports how long until the 30-minute access token and the 7-day refresh
    token expire, and whether re-authentication (bootstrap_auth.py) is needed.
    The refresh token's weekly expiry is the main recurring failure mode.
    """
    status = manager.auth_status()
    # Confirm liveness with a cheap call when the token looks valid.
    if status.get("healthy"):
        try:
            manager.call("get_account_numbers")
            status["live_check"] = "ok"
        except Exception as exc:  # noqa: BLE001 - surface, don't crash the tool
            status["healthy"] = False
            status["live_check"] = "failed"
            status["message"] = str(exc)
    return status
