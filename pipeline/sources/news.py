"""News & signals: Google News RSS (headlines) + GDELT 2.0 (global media tone & attention).

Headlines are tagged with signal categories that can move a company's direction.
"""
from __future__ import annotations

import email.utils
import logging
import re
import urllib.parse
import xml.etree.ElementTree as ET

from .. import net

log = logging.getLogger("100index.news")

SIGNALS = {
    "M&A": r"\b(acquir|acquisition|merger|merge|takeover|buyout|stake in|divest|spin[- ]?off)",
    "Earnings": r"\b(earnings|quarterly results|profit|revenue|guidance|outlook|beats|misses|forecast)",
    "Regulation": r"\b(antitrust|regulator|probe|investigation|fine[ds]?|sanction|ban|tariff|ftc|doj|european commission|sec charges)",
    "Legal": r"\b(lawsuit|sued|court|settlement|verdict|litigation|class action)",
    "Leadership": r"\b(ceo|chief executive|cfo|resign|steps down|appoint|succession|chairman)",
    "Workforce": r"\b(layoff|job cuts|redundanc|strike|hiring freeze|union)",
    "Product": r"\b(launch|unveil|release|new model|chip|ai model|partnership|contract win|deal with)",
    "Capital": r"\b(buyback|dividend|bond|ipo|share sale|rating|downgrade|upgrade|debt)",
}
NEG = r"\b(plunge|slump|falls?|drop|cut|loss|probe|fine|lawsuit|recall|downgrade|warn|crash|decline|weak)"
POS = r"\b(surge|soar|jump|rise|record|beat|upgrade|win|growth|strong|rally|expan)"


def classify(title: str) -> list[str]:
    t = title.lower()
    return [k for k, rx in SIGNALS.items() if re.search(rx, t)]


def headline_tone(title: str) -> int:
    t = title.lower()
    return (1 if re.search(POS, t) else 0) - (1 if re.search(NEG, t) else 0)


def google_news(query: str, limit: int = 12) -> list[dict]:
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": f'"{query}" when:3d', "hl": "en-US", "gl": "US", "ceid": "US:en"})
    root = ET.fromstring(net.get_text(url, min_interval=1.0))
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src = it.find("source")
        pub = it.findtext("pubDate")
        try:
            iso = email.utils.parsedate_to_datetime(pub).isoformat() if pub else None
        except Exception:
            iso = None
        source = src.text if src is not None else ""
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3]
        items.append({"title": title, "url": it.findtext("link"), "source": source,
                      "published": iso, "signals": classify(title), "tone": headline_tone(title)})
        if len(items) >= limit:
            break
    return items


def gdelt(query: str) -> dict:
    """Average media tone (-10..+10) and article volume over the last 7 days."""
    base = "https://api.gdeltproject.org/api/v2/doc/doc"
    q = f'"{query}" sourcelang:english'
    tone = net.get_json(base, params={"query": q, "mode": "timelinetone", "timespan": "7d",
                                      "format": "json"}, min_interval=5.5)
    vals = [p["value"] for s in tone.get("timeline", []) for p in s.get("data", []) if p.get("value")]
    vol = net.get_json(base, params={"query": q, "mode": "timelinevolraw", "timespan": "7d",
                                     "format": "json"}, min_interval=5.5)
    count = sum(p.get("value", 0) for s in vol.get("timeline", []) for p in s.get("data", []))
    return {"tone": sum(vals) / len(vals) if vals else 0.0, "articles_7d": count}


def fetch(company: dict, use_gdelt: bool = True) -> dict:
    out: dict = {"items": [], "tone": None, "articles_7d": None}
    try:
        out["items"] = google_news(company["name"])
    except Exception as e:
        log.warning("news %s: %s", company["slug"], e)
    if use_gdelt:
        try:
            out.update(gdelt(company["name"]))
        except Exception as e:
            log.warning("gdelt %s: %s", company["slug"], e)
    if out["tone"] is None and out["items"]:
        # fallback: headline lexicon tone scaled to GDELT-like range
        out["tone"] = 2.0 * sum(i["tone"] for i in out["items"]) / len(out["items"])
    return out
