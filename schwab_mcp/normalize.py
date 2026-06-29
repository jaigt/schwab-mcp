"""Normalizers: turn schwab-py's deep nested JSON into lean, well-named dicts.

Each function keeps only the fields Claude needs to reason over, with stable
snake_case names. Everything is defensive (.get with defaults) because Schwab's
shapes vary by asset type (equity vs. mutual fund vs. index).
"""

import datetime


def _round(value, digits=2):
    return round(value, digits) if isinstance(value, (int, float)) else value


def iso_from_millis(millis) -> str | None:
    if not millis:
        return None
    return datetime.datetime.fromtimestamp(
        millis / 1000, tz=datetime.timezone.utc
    ).isoformat()


# --- Accounts -------------------------------------------------------------

def account_summary(item: dict, label: str) -> dict:
    sec = item.get("securitiesAccount", {})
    current = sec.get("currentBalances", {})
    aggregated = item.get("aggregatedBalance", {})
    return {
        "account": label,
        "cash_or_margin": sec.get("type"),
        "total_value": _round(
            aggregated.get("liquidationValue")
            or current.get("liquidationValue")
        ),
        "cash": _round(
            current.get("cashBalance")
            or current.get("cashAvailableForTrading")
        ),
        "position_count": len(sec.get("positions", [])),
    }


def position(p: dict) -> dict:
    inst = p.get("instrument", {})
    quantity = (p.get("longQuantity") or 0) - (p.get("shortQuantity") or 0)
    return {
        "symbol": inst.get("symbol"),
        "description": inst.get("description"),
        "asset_type": inst.get("assetType"),
        "quantity": quantity,
        "market_value": _round(p.get("marketValue")),
        "average_price": _round(p.get("averagePrice")),
        "day_pnl": _round(p.get("currentDayProfitLoss")),
        "day_pnl_pct": _round(p.get("currentDayProfitLossPercentage")),
        "open_pnl": _round(p.get("longOpenProfitLoss")),
    }


def balances(item: dict) -> dict:
    sec = item.get("securitiesAccount", {})
    current = sec.get("currentBalances", {})
    aggregated = item.get("aggregatedBalance", {})
    fields = {
        "liquidation_value": "liquidationValue",
        "cash_balance": "cashBalance",
        "available_funds": "availableFunds",
        "buying_power": "buyingPower",
        "cash_available_for_trading": "cashAvailableForTrading",
        "equity": "equity",
        "long_market_value": "longMarketValue",
        "money_market_fund": "moneyMarketFund",
    }
    out = {
        name: _round(current[key])
        for name, key in fields.items()
        if current.get(key) is not None
    }
    if aggregated.get("liquidationValue") is not None:
        out["total_value"] = _round(aggregated["liquidationValue"])
    return out


def transaction(t: dict) -> dict:
    items = []
    for transfer in t.get("transferItems", []):
        inst = transfer.get("instrument", {})
        items.append(
            {
                "symbol": inst.get("symbol"),
                "asset_type": inst.get("assetType"),
                "amount": transfer.get("amount"),
                "price": _round(transfer.get("price")),
                "cost": _round(transfer.get("cost")),
            }
        )
    return {
        "date": t.get("time"),
        "type": t.get("type"),
        "status": t.get("status"),
        "net_amount": _round(t.get("netAmount")),
        "description": t.get("description"),
        "items": items,
    }


def order(o: dict, label: str) -> dict:
    legs = []
    for leg in o.get("orderLegCollection", []):
        inst = leg.get("instrument", {})
        legs.append(
            {
                "symbol": inst.get("symbol"),
                "instruction": leg.get("instruction"),
                "quantity": leg.get("quantity"),
            }
        )
    return {
        "account": label,
        "entered_time": o.get("enteredTime"),
        "status": o.get("status"),
        "order_type": o.get("orderType"),
        "quantity": o.get("quantity"),
        "filled_quantity": o.get("filledQuantity"),
        "price": _round(o.get("price")),
        "duration": o.get("duration"),
        "legs": legs,
    }


# --- Market data ----------------------------------------------------------

def quote(symbol: str, body: dict) -> dict:
    q = body.get("quote", {})
    ref = body.get("reference", {})
    return {
        "symbol": symbol,
        "description": ref.get("description"),
        "asset_type": body.get("assetMainType"),
        "last": _round(q.get("lastPrice") or q.get("nAV")),
        "bid": _round(q.get("bidPrice")),
        "ask": _round(q.get("askPrice")),
        "net_change": _round(q.get("netChange")),
        "pct_change": _round(q.get("netPercentChange")),
        "volume": q.get("totalVolume"),
        "open": _round(q.get("openPrice")),
        "high": _round(q.get("highPrice")),
        "low": _round(q.get("lowPrice")),
        "prev_close": _round(q.get("closePrice")),
        "week52_high": _round(q.get("52WeekHigh")),
        "week52_low": _round(q.get("52WeekLow")),
        "nav": _round(q.get("nAV")),
    }


def candle(c: dict) -> dict:
    return {
        "datetime": iso_from_millis(c.get("datetime")),
        "open": c.get("open"),
        "high": c.get("high"),
        "low": c.get("low"),
        "close": c.get("close"),
        "volume": c.get("volume"),
    }


def fundamental(inst: dict) -> dict:
    f = inst.get("fundamental", {})
    return {
        "symbol": inst.get("symbol"),
        "description": inst.get("description"),
        "pe_ratio": _round(f.get("peRatio")),
        "eps": _round(f.get("eps")),
        "dividend_yield": _round(f.get("divYield")),
        "dividend_amount": _round(f.get("dividendAmount")),
        "market_cap": f.get("marketCap"),
        "pb_ratio": _round(f.get("pbRatio")),
        "beta": _round(f.get("beta")),
        "week52_high": _round(f.get("high52")),
        "week52_low": _round(f.get("low52")),
        "avg_volume_10d": f.get("avg10DaysVolume"),
        "avg_volume_1y": f.get("avg1YearVolume"),
    }


def instrument(inst: dict) -> dict:
    return {
        "symbol": inst.get("symbol"),
        "description": inst.get("description"),
        "asset_type": inst.get("assetType"),
        "exchange": inst.get("exchange"),
        "cusip": inst.get("cusip"),
    }


def mover(m: dict) -> dict:
    # Schwab's movers endpoint returns netPercentChange as a fraction (0.08 = 8%),
    # unlike the quotes endpoint which returns it already as a percent. Convert to
    # percent here so pct_change means the same thing across both tools.
    pct = m.get("netPercentChange")
    return {
        "symbol": m.get("symbol"),
        "description": m.get("description"),
        "last": _round(m.get("lastPrice")),
        "net_change": _round(m.get("netChange")),
        "pct_change": _round(pct * 100) if isinstance(pct, (int, float)) else None,
        "volume": m.get("volume") or m.get("totalVolume"),
        "direction": m.get("direction"),
    }


def market_hours(data: dict) -> dict:
    out = {}
    for _market, products in (data or {}).items():
        for code, info in (products or {}).items():
            name = info.get("product") or code
            out[name] = {
                "is_open": info.get("isOpen"),
                "date": info.get("date"),
                "session_hours": info.get("sessionHours"),
            }
    return out
