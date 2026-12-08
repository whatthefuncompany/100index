"""The 100index Power Score.

Every candidate is scored 0-100 on six pillars, each a percentile rank within the
whole candidate universe, then combined with fixed weights.
"""
from __future__ import annotations

import math

PILLARS = [
    # key, label, weight, description
    ("market", "Market value", 0.30, "Equity market capitalisation in USD (log-scaled)."),
    ("revenue", "Revenue", 0.20, "Latest fiscal-year revenue from official filings."),
    ("profit", "Profitability", 0.20, "Latest fiscal-year net income attributable to shareholders."),
    ("balance", "Balance-sheet scale", 0.10, "Total assets: the economic weight a group controls."),
    ("momentum", "Momentum", 0.10, "Blend of 1-year (60%) and 3-month (40%) share-price performance."),
    ("sentiment", "News sentiment", 0.10, "Global media tone over 7 days (GDELT), with headline signals."),
]


def _pct_rank(values: list[float | None]) -> list[float]:
    """Average-rank percentile (0..100). Missing values get the median (50)."""
    present = sorted((v, i) for i, v in enumerate(values) if v is not None)
    out = [50.0] * len(values)
    n = len(present)
    if n < 2:
        return out
    j = 0
    while j < n:
        k = j
        while k + 1 < n and present[k + 1][0] == present[j][0]:
            k += 1
        pct = ((j + k) / 2) / (n - 1) * 100
        for m in range(j, k + 1):
            out[present[m][1]] = pct
        j = k + 1
    return out


def _log(v):
    return math.log10(v) if v and v > 0 else None


def score(companies: list[dict]) -> None:
    """Mutates companies: adds `pillars` dict and `score`."""
    def momentum(c):
        r1, r3 = c.get("ret1y"), c.get("ret3m")
        if r1 is None and r3 is None:
            return None
        if r3 is None:
            return r1
        if r1 is None:
            return r3
        return 0.6 * r1 + 0.4 * r3

    raw = {
        "market": [_log(c.get("mcap")) for c in companies],
        "revenue": [_log(c.get("revenue")) for c in companies],
        "profit": [c.get("net_income") for c in companies],
        "balance": [_log(c.get("assets")) for c in companies],
        "momentum": [momentum(c) for c in companies],
        "sentiment": [c.get("news_tone") for c in companies],
    }
    pct = {k: _pct_rank(v) for k, v in raw.items()}
    for i, c in enumerate(companies):
        c["pillars"] = {k: round(pct[k][i], 1) for k, *_ in PILLARS}
        c["score"] = round(sum(pct[k][i] * w for k, _, w, _ in PILLARS), 2)
