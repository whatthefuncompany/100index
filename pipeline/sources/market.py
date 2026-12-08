"""Market data: last price, currency, 1-year daily closes (Yahoo Finance chart endpoint) + FX."""
from __future__ import annotations

import logging

from .. import net

log = logging.getLogger("100index.market")
CHART = "https://query2.finance.yahoo.com/v8/finance/chart/{sym}"

# Quotes in minor units
MINOR_UNITS = {"GBp": ("GBP", 100), "GBX": ("GBP", 100), "ZAc": ("ZAR", 100), "ILA": ("ILS", 100)}

_fx_cache: dict[str, float] = {"USD": 1.0}


def chart(symbol: str, rng: str = "1y", interval: str = "1d") -> dict:
    data = net.get_json(CHART.format(sym=symbol), params={"range": rng, "interval": interval},
                        min_interval=0.4)
    res = data["chart"]["result"][0]
    meta = res["meta"]
    ts = res.get("timestamp") or []
    closes = (res.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
    series = [(t, c) for t, c in zip(ts, closes) if c is not None]
    currency = meta.get("currency") or "USD"
    divisor = 1
    if currency in MINOR_UNITS:
        currency, divisor = MINOR_UNITS[currency]
    price = meta.get("regularMarketPrice") or (series[-1][1] if series else None)
    return {
        "price": price / divisor if price else None,
        "currency": currency,
        "exchange": meta.get("fullExchangeName") or meta.get("exchangeName"),
        "market_time": meta.get("regularMarketTime"),
        "series": [(t, c / divisor) for t, c in series],
    }


def fx_to_usd(currency: str) -> float:
    """USD value of one unit of `currency`."""
    currency = (currency or "USD").upper()
    if currency in _fx_cache:
        return _fx_cache[currency]
    data = chart(f"{currency}USD=X", rng="5d")
    rate = data["price"]
    if not rate:
        raise RuntimeError(f"no FX rate for {currency}")
    _fx_cache[currency] = rate
    return rate


def fetch(company: dict) -> dict:
    c = chart(company["ticker"])
    fx = fx_to_usd(c["currency"])
    series = c["series"]
    out = {
        "price": c["price"],
        "currency": c["currency"],
        "exchange": c["exchange"],
        "fx_usd": fx,
        "price_usd": c["price"] * fx if c["price"] else None,
        "series": [(t, round(p, 4)) for t, p in series],
    }
    if series:
        first = series[0][1]
        out["ret1y"] = (c["price"] / first - 1) * 100 if first else None
        idx_3m = max(0, len(series) - 63)
        out["ret3m"] = (c["price"] / series[idx_3m][1] - 1) * 100
        if len(series) >= 2:
            out["chg1d"] = (series[-1][1] / series[-2][1] - 1) * 100
    return out
