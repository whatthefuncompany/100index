"""Static site generator: data/latest.json + history -> site/ (plain HTML/CSS/JS, no server)."""
from __future__ import annotations

import collections
import datetime as dt
import json
import shutil
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import charts

ROOT = Path(__file__).resolve().parent.parent
DATA, SITE = ROOT / "data", ROOT / "site"

REGION_ORDER = ["North America", "Europe", "Greater China", "Japan", "Latin America", "Asia-Pacific"]
REGION_SLOT = {r: i + 1 for i, r in enumerate(REGION_ORDER)}
REGION_NOTE = {
    "North America": "SEC EDGAR · Delaware & state registries · Canadian SEDAR+",
    "Europe": "ESEF/ESMA filings · national business registers via GLEIF (BRIS network)",
    "Greater China": "SAMR unified social credit codes via GLEIF · HKEX & SSE/SZSE listings",
    "Japan": "NTA corporate numbers via GLEIF · EDINET & 20-F filings",
    "Latin America": "CNPJ (Receita Federal) & Mexican RPC via GLEIF · CVM/CNBV filings",
    "Asia-Pacific": "KRX, NSE, TWSE, ASX & Tadawul listings · local registers via GLEIF",
}
FLAGS = {}


def flag(cc: str) -> str:
    return "".join(chr(0x1F1E6 + ord(ch) - 65) for ch in cc.upper()) if len(cc) == 2 else ""


def money(v, digits=None):
    if v is None:
        return "—"
    if abs(v) >= 1000:
        return f"${v/1000:.2f}T"
    if abs(v) >= 100:
        return f"${v:.0f}B"
    if abs(v) >= 10:
        return f"${v:.1f}B"
    return f"${v:.2f}B"


def pct(v, signed=True):
    if v is None:
        return "—"
    return f"{v:+.1f}%" if signed else f"{v:.1f}%"


def num(v, d=0):
    return "—" if v is None else f"{v:,.{d}f}"


def nice_date(s):
    try:
        return dt.date.fromisoformat(s[:10]).strftime("%d %b %Y")
    except Exception:
        return s or "—"


def build():
    latest = json.loads((DATA / "latest.json").read_text("utf-8"))
    companies = latest["companies"]
    index = [c for c in companies if c["in_index"]]
    watch = [c for c in companies if not c["in_index"]]

    history = []
    for p in sorted((DATA / "history").glob("*.json")):
        h = json.loads(p.read_text("utf-8"))
        history.append(h)
    rank_hist = collections.defaultdict(list)
    for h in history[-365:]:
        for slug, r in h["ranks"].items():
            rank_hist[slug].append((h["date"], r["rank"]))

    # aggregates
    total_mcap = sum(c["mcap"] or 0 for c in index)
    regions = []
    for r in REGION_ORDER:
        members = [c for c in index if c["region"] == r]
        regions.append({
            "name": r, "slot": REGION_SLOT[r], "count": len(members),
            "mcap": sum(c["mcap"] or 0 for c in members),
            "revenue": sum(c["revenue"] or 0 for c in members),
            "profit": sum(c["net_income"] or 0 for c in members),
            "members": members, "note": REGION_NOTE[r],
            "watch": [c for c in watch if c["region"] == r],
            "slug": r.lower().replace(" ", "-"),
        })
    sectors = collections.defaultdict(list)
    for c in index:
        sectors[c["sector"]].append(c)
    sectors = sorted(({"name": k, "members": v, "count": len(v),
                       "mcap": sum(c["mcap"] or 0 for c in v),
                       "avg_score": sum(c["score"] for c in v) / len(v),
                       "slug": k.lower().replace(" & ", "-").replace(" ", "-")}
                      for k, v in sectors.items()), key=lambda s: -s["mcap"])

    have_prev = any(c["prev_rank"] for c in companies)
    risers = sorted([c for c in index if (c["rank_change"] or 0) > 0], key=lambda c: -c["rank_change"])[:10]
    fallers = sorted([c for c in companies if (c["rank_change"] or 0) < 0 and (c["prev_rank"] or 999) <= 100],
                     key=lambda c: c["rank_change"])[:10]
    entries = [c for c in index if c["prev_rank"] and c["prev_rank"] > 100]
    exits = [c for c in watch if c["prev_rank"] and c["prev_rank"] <= 100]
    day_movers = sorted([c for c in index if c.get("chg1d") is not None],
                        key=lambda c: -abs(c["chg1d"]))[:10]

    signals = []
    for c in index:
        for it in (c.get("news") or {}).get("items", []):
            if it.get("signals"):
                signals.append({**it, "company": c})
    signals.sort(key=lambda s: s.get("published") or "", reverse=True)
    signal_counts = collections.Counter(s for it in signals for s in it["signals"])

    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape())
    env.filters.update(money=money, pct=pct, num=num, flag=flag, nice_date=nice_date,
                       tojson_compact=lambda o: json.dumps(o, separators=(",", ":")))
    env.globals.update(
        meta=latest, date=latest["date"], live=latest["mode"] == "live",
        pillars=latest["pillars"], region_slot=REGION_SLOT, charts=charts,
        regions=regions, year=dt.date.today().year,
        total_mcap=total_mcap,
    )

    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "company").mkdir(parents=True)
    shutil.copytree(ROOT / "static", SITE / "assets")

    def render(tpl, out, root="", **ctx):
        html = env.get_template(tpl).render(root=root, page=out, **ctx)
        (SITE / out).write_text(html, "utf-8")

    top_region_bar = charts.share_bar(regions, total_mcap)
    render("index.html", "index.html", index=index, top10=index[:10], share_bar=top_region_bar,
           signals=signals[:8], risers=risers[:5], fallers=fallers[:5], have_prev=have_prev,
           sectors=sectors)
    render("regions.html", "regions.html", share_bar=top_region_bar)
    render("sectors.html", "sectors.html", sectors=sectors, sector_chart=charts.hbars(
        [(s["name"], s["mcap"], money(s["mcap"])) for s in sectors]))
    render("movers.html", "movers.html", risers=risers, fallers=fallers, entries=entries,
           exits=exits, day_movers=day_movers, have_prev=have_prev)
    render("signals.html", "signals.html", signals=signals[:150], signal_counts=signal_counts)
    render("methodology.html", "methodology.html")
    render("data.html", "data.html", companies=companies, history=history[-30:])

    for c in companies:
        prices = json.loads((DATA / "prices" / f"{c['slug']}.json").read_text("utf-8")) \
            if (DATA / "prices" / f"{c['slug']}.json").exists() else {"points": []}
        peers = [p for p in index if p["sector"] == c["sector"] and p["slug"] != c["slug"]][:6]
        render("company.html", f"company/{c['slug']}.html", root="../", c=c,
               price_chart=charts.line(prices["points"], currency=(c.get("market") or {}).get("currency") or "",
                                       synthetic=prices.get("synthetic", False)),
               rank_chart=charts.rank_line(rank_hist.get(c["slug"], [])),
               peers=peers, synthetic=prices.get("synthetic", False))

    # public JSON API
    api = SITE / "api"
    api.mkdir()
    (api / "index.json").write_text(json.dumps({
        "date": latest["date"], "generated": latest["generated"], "mode": latest["mode"],
        "pillars": latest["pillars"],
        "ranking": [{k: c.get(k) for k in ("rank", "slug", "name", "ticker", "hq", "region", "sector",
                                           "score", "pillars", "mcap", "revenue", "net_income", "assets",
                                           "ret1y", "rank_change")} | {"lei": (c.get("registry") or {}).get("lei")}
                    for c in index]}, ensure_ascii=False, indent=1), "utf-8")
    print(f"built {len(companies)} company pages -> {SITE}")


if __name__ == "__main__":
    build()
