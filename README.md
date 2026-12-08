# 100index

A daily, rules-based ranking of the 100 most powerful companies in the world.

## How it works

```
config/universe.csv   ← candidate universe (135 groups, US · EU/UK · China · Japan · LATAM · APAC)
        │
pipeline/run.py       ← daily collector
  ├─ sources/gleif.py     business-register identity (LEI, register, register no., legal form, HQ)
  ├─ sources/filings.py   SEC EDGAR XBRL (10-K / 20-F / 40-F) + ESEF reports (filings.xbrl.org)
  ├─ sources/market.py    exchange prices, 1-year history, FX → USD
  └─ sources/news.py      Google News headlines + GDELT media tone/volume, event tagging
        │
pipeline/scoring.py   ← Power Score: 6 percentile pillars, weighted
        │
data/latest.json, data/history/<date>.json, data/prices/<slug>.json, data/state.json
        │
pipeline/build.py     ← static site → site/  (ranking, 135 company pages, regions,
                         sectors, movers, signals, methodology, open JSON API)
```

Every value is stored with its **source and date**. If a source fails, the last verified
value is kept and flagged (see the *Data* page), so the index never silently drops a company.

### Power Score weights

| Pillar | Weight |
|---|---|
| Market value | 30% |
| Revenue | 20% |
| Profitability (net income) | 20% |
| Balance-sheet scale (total assets) | 10% |
| Momentum (1Y 60% + 3M 40%) | 10% |
| News sentiment (GDELT tone) | 10% |

## Run locally

```bash
pip install -r requirements.txt
python -m pipeline.run            # live run (≈25 min, GDELT is rate-limited)
python -m pipeline.run --no-gdelt # faster: headline-lexicon sentiment
python -m pipeline.run --offline  # no network, seed data (preview)
python -m pipeline.build          # writes site/
```

## Daily automation

`.github/workflows/daily.yml` runs every day at 05:17 UTC on GitHub Actions: collect → score →
commit the snapshot to `data/` → build → deploy to GitHub Pages. Point the `100index.com`
DNS at GitHub Pages (or copy `site/` to any static host / CDN).

Set the repository variable `SEC_USER_AGENT` (e.g. `100index research data@100index.com`):
the SEC requires a contact in the User-Agent.

## Extending coverage

* Add companies: append a row to `config/universe.csv` (`ticker` = exchange symbol as used by
  Yahoo Finance, `sec_ticker` = US ticker/ADR if the company files with the SEC). Seed numbers are
  only used until the first live sync. An `lei` column can pin the exact legal entity.
* Planned adapters (need API keys or have no public API): Japan **EDINET** (free key),
  UK **Companies House** (free key), Brazil **CVM** open data, China **CNINFO**.
  Each would be one more function in `pipeline/sources/filings.py`.
