"""Official financial statements.

* SEC EDGAR XBRL "companyfacts" - US 10-K filers and foreign 20-F/40-F filers
  (covers many Chinese, Japanese, European and Latin American groups listed in the US).
* filings.xbrl.org - ESEF annual reports of EU/EEA (and UK) issuers, looked up by LEI.

Both return revenue, net income, total assets (and shares outstanding where tagged),
converted to USD.
"""
from __future__ import annotations

import datetime as dt
import logging
import os

from .. import net
from . import market

log = logging.getLogger("100index.filings")
SEC_UA = {"User-Agent": os.environ.get("SEC_USER_AGENT", "100index research admin@100index.com")}

CONCEPTS = {
    "revenue": [("us-gaap", "Revenues"),
                ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
                ("us-gaap", "SalesRevenueNet"), ("ifrs-full", "Revenue"),
                ("us-gaap", "RevenuesNetOfInterestExpense"), ("ifrs-full", "RevenueFromContractsWithCustomers")],
    "net_income": [("us-gaap", "NetIncomeLoss"), ("ifrs-full", "ProfitLossAttributableToOwnersOfParent"),
                   ("ifrs-full", "ProfitLoss"), ("us-gaap", "ProfitLoss")],
    "assets": [("us-gaap", "Assets"), ("ifrs-full", "Assets")],
}
ANNUAL_FORMS = {"10-K", "20-F", "40-F", "10-K/A", "20-F/A"}

_ticker_map: dict[str, int] | None = None


def _cik(ticker: str) -> int | None:
    global _ticker_map
    if _ticker_map is None:
        raw = net.get_json("https://www.sec.gov/files/company_tickers.json", headers=SEC_UA,
                           min_interval=0.15)
        _ticker_map = {v["ticker"].upper(): int(v["cik_str"]) for v in raw.values()}
    return _ticker_map.get(ticker.upper().replace(".", "-"))


def _days(a: str, b: str) -> int:
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def _latest_annual(units: dict, instant: bool) -> tuple[float, str, str] | None:
    best = None
    for unit, facts in units.items():
        for f in facts:
            if f.get("form") not in ANNUAL_FORMS:
                continue
            if not instant and (not f.get("start") or not 300 < _days(f["start"], f["end"]) < 380):
                continue
            key = (f["end"], f.get("filed", ""))
            if best is None or key > best[0]:
                best = (key, f["val"], unit, f["end"])
    return (best[1], best[2], best[3]) if best else None


def sec(company: dict) -> dict | None:
    t = company.get("sec_ticker")
    if not t:
        return None
    cik = _cik(t)
    if not cik:
        return None
    facts = net.get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json",
                         headers=SEC_UA, min_interval=0.15)["facts"]
    out: dict = {"cik": cik, "source": "SEC EDGAR XBRL", "source_url":
                 f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}"}
    for field, candidates in CONCEPTS.items():
        found = []
        for tax, concept in candidates:
            node = facts.get(tax, {}).get(concept)
            if node:
                r = _latest_annual(node["units"], instant=(field == "assets"))
                if r:
                    found.append(r)
        if found:
            val, unit, end = max(found, key=lambda r: r[2])  # most recent fiscal year wins
            cur = unit.split("/")[0].upper()
            out[field] = val * market.fx_to_usd(cur) / 1e9
            out["fiscal_year_end"] = max(out.get("fiscal_year_end", ""), end)
            out["reporting_currency"] = cur
    shares = facts.get("dei", {}).get("EntityCommonStockSharesOutstanding")
    if shares:
        rows = shares["units"].get("shares", [])
        if rows:
            last = max(r["end"] for r in rows)
            # multi-class issuers (e.g. Alphabet) report one row per class for the same date
            latest = {r.get("frame") or r["accn"] + str(i): r["val"]
                      for i, r in enumerate(rows) if r["end"] == last}
            out["shares_outstanding"] = sum(latest.values())
            out["shares_date"] = last
    return out if len(out) > 3 else None


def esef(company: dict, lei: str | None) -> dict | None:
    if not lei or company["region"] != "Europe":
        return None
    q = net.get_json("https://filings.xbrl.org/api/filings", params={
        "filter": f'[{{"name":"entity.identifier","op":"eq","val":"{lei}"}}]',
        "sort": "-period_end", "page[size]": 3})
    for filing in q.get("data", []):
        jurl = filing["attributes"].get("json_url")
        if not jurl:
            continue
        doc = net.get_json("https://filings.xbrl.org" + jurl, timeout=90)
        out = _parse_xbrl_json(doc)
        if out:
            out.update(source="ESEF annual report (filings.xbrl.org)",
                       source_url="https://filings.xbrl.org" + jurl)
            return out
    return None


def _parse_xbrl_json(doc: dict) -> dict | None:
    std = {"concept", "entity", "period", "unit", "language"}
    wanted = {f"{tax}:{c}": field for field, cands in CONCEPTS.items() for tax, c in cands}
    best: dict[str, tuple] = {}
    for fact in doc.get("facts", {}).values():
        d = fact.get("dimensions", {})
        field = wanted.get(d.get("concept"))
        if not field or set(d) - std or "unit" not in d:
            continue
        period = d["period"]
        end = period.split("/")[-1][:10]
        if "/" in period:  # xBRL-JSON period ends are exclusive (midnight of next day)
            end = (dt.date.fromisoformat(end) - dt.timedelta(days=1)).isoformat()
        if "/" in period and not 300 < _days(period[:10], end) < 380:  # annual only
            continue
        try:
            val = float(fact["value"])
        except (TypeError, ValueError):
            continue
        if field not in best or end > best[field][0]:
            best[field] = (end, val, d["unit"].split(":")[-1])
    if not best:
        return None
    out = {}
    for field, (end, val, cur) in best.items():
        out[field] = val * market.fx_to_usd(cur) / 1e9
        out["fiscal_year_end"] = max(out.get("fiscal_year_end", ""), end)
        out["reporting_currency"] = cur
    return out


def fetch(company: dict, lei: str | None) -> dict | None:
    for fn in (lambda: sec(company), lambda: esef(company, lei)):
        try:
            r = fn()
            if r:
                return r
        except Exception as e:
            log.warning("filings %s: %s", company["slug"], e)
    return None
