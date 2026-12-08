"""Daily orchestrator.

    python -m pipeline.run              # live run: fetch everything, score, write data/
    python -m pipeline.run --offline    # no network: rebuild from seed/last state (preview)
    python -m pipeline.run --no-gdelt   # skip GDELT tone (faster; uses headline tone)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import logging
import math
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import scoring
from .sources import filings, gleif, market, news

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
log = logging.getLogger("100index")

NUMERIC = ["mcap", "revenue", "net_income", "assets", "employees", "ret1y"]
# Share counts from SEC "dei" cover several share classes priced differently.
NO_SEC_SHARES = {"berkshire"}


def load_universe() -> list[dict]:
    rows = []
    with open(ROOT / "config" / "universe.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for k in NUMERIC:
                r[k] = float(r[k]) if r.get(k) not in (None, "") else None
            rows.append(r)
    return rows


def load_json(path: Path, default):
    return json.loads(path.read_text("utf-8")) if path.exists() else default


def save_json(path: Path, obj, compact=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":") if compact else None,
                               indent=None if compact else 1), "utf-8")


class Field:
    """Value + provenance; falls back to previous state, then seed."""

    def __init__(self, state: dict, today: str):
        self.state, self.today = state, today

    def set(self, key, value, source):
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return
        self.state[key] = {"v": value, "src": source, "asof": self.today}

    def get(self, key):
        f = self.state.get(key)
        return f["v"] if f else None


def collect(c: dict, prev: dict, today: str, offline: bool, use_gdelt: bool) -> dict:
    st = prev.get("fields", {})
    for k in NUMERIC:  # seed values are the last resort
        if k not in st and c[k] is not None:
            st[k] = {"v": c[k], "src": "Seed estimate", "asof": "seed"}
    F = Field(st, today)
    rec = {k: c[k] for k in ("slug", "name", "ticker", "sec_ticker", "hq", "region", "sector")}
    rec["registry"] = prev.get("registry")
    rec["news"] = prev.get("news", {"items": []})
    rec["filing"] = prev.get("filing")
    rec["market"] = prev.get("market", {})
    rec["implied_shares"] = prev.get("implied_shares")
    rec["errors"] = []
    series = None

    if not offline:
        try:
            reg = gleif.lookup({**c, "lei": prev.get("registry", {}) and prev["registry"].get("lei")})
            if reg:
                rec["registry"] = {**reg, "asof": today}
        except Exception as e:
            rec["errors"].append(f"registry: {e}")
        lei = (rec["registry"] or {}).get("lei")

        fin = filings.fetch(c, lei)
        if fin:
            rec["filing"] = {k: fin.get(k) for k in ("source", "source_url", "fiscal_year_end",
                                                      "reporting_currency", "cik")}
            rec["filing"]["asof"] = today
            for k in ("revenue", "net_income", "assets"):
                F.set(k, fin.get(k), fin["source"])

        try:
            m = market.fetch(c)
            series = m.pop("series")
            rec["market"] = {**m, "asof": today}
            F.set("ret1y", m.get("ret1y"), "Yahoo Finance")
            F.set("ret3m", m.get("ret3m"), "Yahoo Finance")
            F.set("chg1d", m.get("chg1d"), "Yahoo Finance")
            px = m.get("price_usd")
            shares = None
            if fin and fin.get("shares_outstanding") and c["slug"] not in NO_SEC_SHARES \
                    and c["ticker"] == c["sec_ticker"]:
                shares = fin["shares_outstanding"]
                F.set("mcap", px * shares / 1e9, "Price × SEC shares outstanding")
            elif px:
                if not rec["implied_shares"]:
                    seed = st["mcap"]["v"]
                    rec["implied_shares"] = seed * 1e9 / px  # one-time calibration
                F.set("mcap", px * rec["implied_shares"] / 1e9, "Price × calibrated share count")
        except Exception as e:
            rec["errors"].append(f"market: {e}")

        try:
            n = news.fetch(c, use_gdelt=use_gdelt)
            if n["items"] or n["tone"] is not None:
                rec["news"] = {**n, "asof": today}
                F.set("news_tone", n["tone"], "GDELT media tone" if use_gdelt else "Headline lexicon")
        except Exception as e:
            rec["errors"].append(f"news: {e}")

    for k in ["mcap", "revenue", "net_income", "assets", "employees", "ret1y", "ret3m", "chg1d",
              "news_tone"]:
        rec[k] = F.get(k)
    rec["fields"] = st
    return rec, series


def synthetic_series(slug: str, ret1y: float, days: int = 252) -> list:
    """Preview-only random walk that ends at the seed 1y return. Flagged as synthetic."""
    rnd = random.Random(slug)
    end = dt.date.today()
    target = math.log(1 + ret1y / 100)
    steps = [rnd.gauss(0, 0.017) for _ in range(days)]
    drift = (target - sum(steps)) / days
    v, out = 100.0, []
    for i, s in enumerate(steps):
        v *= math.exp(s + drift)
        d = end - dt.timedelta(days=int((days - i) * 365 / days))
        out.append([d.isoformat(), round(v, 2)])
    return out


def merge_prices(slug: str, series, offline: bool, ret1y) -> dict:
    path = DATA / "prices" / f"{slug}.json"
    cur = load_json(path, {"synthetic": False, "points": []})
    if series:
        pts = {d: p for d, p in cur["points"]} if not cur.get("synthetic") else {}
        for t, p in series:
            pts[dt.datetime.fromtimestamp(t, dt.timezone.utc).date().isoformat()] = p
        cur = {"synthetic": False, "points": sorted(pts.items())[-760:]}
        save_json(path, cur, compact=True)
    elif offline and not cur["points"] and ret1y is not None:
        cur = {"synthetic": True, "points": synthetic_series(slug, ret1y)}
        save_json(path, cur, compact=True)
    return cur


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--no-gdelt", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--date", default=dt.date.today().isoformat())
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    today = a.date
    universe = load_universe()
    state = load_json(DATA / "state.json", {})
    # GDELT is rate-limited per client -> news runs sequentially when enabled
    workers = 1 if (not a.offline and not a.no_gdelt) else a.workers

    def job(c):
        log.info("collect %s", c["slug"])
        return collect(c, state.get(c["slug"], {}), today, a.offline, not a.no_gdelt)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(job, universe))

    companies = []
    for rec, series in results:
        prices = merge_prices(rec["slug"], series, a.offline, rec.get("ret1y"))
        rec["spark"] = [p for _, p in prices["points"][-90:]][::3]
        rec["synthetic_prices"] = prices.get("synthetic", False)
        companies.append(rec)

    scoring.score(companies)
    companies.sort(key=lambda c: -c["score"])

    hist_dir = DATA / "history"
    prev_files = sorted(p for p in hist_dir.glob("*.json") if p.stem < today)
    prev = load_json(prev_files[-1], {}) if prev_files else {}
    prev_rank = {s: r["rank"] for s, r in prev.get("ranks", {}).items()}
    prev_score = {s: r["score"] for s, r in prev.get("ranks", {}).items()}

    for i, c in enumerate(companies, 1):
        c["rank"] = i
        c["in_index"] = i <= 100
        pr = prev_rank.get(c["slug"])
        c["prev_rank"] = pr
        c["rank_change"] = (pr - i) if pr else None
        c["score_change"] = round(c["score"] - prev_score[c["slug"]], 2) if c["slug"] in prev_score else None

    new_state = {c["slug"]: {k: c[k] for k in ("fields", "registry", "filing", "market", "news",
                                              "implied_shares")} for c in companies}
    save_json(DATA / "state.json", new_state)
    save_json(hist_dir / f"{today}.json", {
        "date": today,
        "mode": "seed" if a.offline else "live",
        "ranks": {c["slug"]: {"rank": c["rank"], "score": c["score"], "mcap": c["mcap"]}
                  for c in companies},
    }, compact=True)

    ok = sum(1 for c in companies if not c["errors"])
    save_json(DATA / "latest.json", {
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date": today,
        "mode": "seed" if a.offline and not any(
            f.get("asof") not in ("seed", None) for c in companies for f in c["fields"].values()) else "live",
        "pillars": [{"key": k, "label": l, "weight": w, "desc": d} for k, l, w, d in scoring.PILLARS],
        "health": {"candidates": len(companies), "clean": ok,
                   "errors": {c["slug"]: c["errors"] for c in companies if c["errors"]}},
        "companies": [{k: v for k, v in c.items() if k != "fields"} | {
            "provenance": {k: {"src": f["src"], "asof": f["asof"]} for k, f in c["fields"].items()}}
            for c in companies],
    })
    log.info("done: %d candidates, %d clean, top=%s", len(companies), ok, companies[0]["name"])


if __name__ == "__main__":
    main()
