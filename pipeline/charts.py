"""Server-rendered SVG charts. Colours come from CSS custom properties (see static/style.css)."""
from __future__ import annotations

import datetime as dt
import json

from markupsafe import Markup, escape


def _share(v):
    return "<1%" if 0 < v < 1 else f"{v:.0f}%"


def share_bar(regions, total) -> Markup:
    """Stacked 100% bar of market value by region, with legend."""
    if not total:
        return Markup("")
    W, H, gap = 1000, 14, 2
    x, parts = 0.0, []
    segs = [r for r in regions if r["mcap"] > 0]
    for i, r in enumerate(segs):
        w = r["mcap"] / total * W
        draw_w = max(w - (gap if i < len(segs) - 1 else 0), 1)
        share = r["mcap"] / total * 100
        tip = f"{r['name']}: {share:.1f}% of index value · {r['count']} companies"
        parts.append(f'<rect x="{x:.1f}" y="0" width="{draw_w:.1f}" height="{H}" rx="3" '
                     f'fill="var(--series-{r["slot"]})" data-tip="{escape(tip)}"/>')
        x += w
    svg = (f'<svg class="sharebar" viewBox="0 0 {W} {H}" preserveAspectRatio="none" role="img" '
           f'aria-label="Share of index market value by region">{"".join(parts)}</svg>')
    legend = "".join(
        f'<li><span class="key" style="background:var(--series-{r["slot"]})"></span>{escape(r["name"])}'
        f' <b>{_share(r["mcap"]/total*100)}</b></li>' for r in regions)
    return Markup(f'{svg}<ul class="legend">{legend}</ul>')


def hbars(rows, max_v=None) -> Markup:
    """rows: (label, value, display). Single-series horizontal bars."""
    max_v = max_v or max((v for _, v, _ in rows), default=1) or 1
    out = []
    for label, v, disp in rows:
        w = max(v / max_v * 100, 0.5)
        out.append(f'<div class="hbar" data-tip="{escape(label)}: {escape(disp)}"><span class="hl">{escape(label)}</span>'
                   f'<span class="track"><span class="fill" style="width:{w:.1f}%"></span></span>'
                   f'<span class="hv">{escape(disp)}</span></div>')
    return Markup('<div class="hbars">' + "".join(out) + "</div>")


def spark(values, w=96, h=26) -> Markup:
    if not values or len(values) < 2:
        return Markup("")
    lo, hi = min(values), max(values)
    rng = (hi - lo) or 1
    pts = " ".join(f"{i/(len(values)-1)*w:.1f},{h-2-(v-lo)/rng*(h-4):.1f}" for i, v in enumerate(values))
    cls = "up" if values[-1] >= values[0] else "down"
    return Markup(f'<svg class="spark {cls}" viewBox="0 0 {w} {h}" width="{w}" height="{h}" aria-hidden="true">'
                  f'<polyline points="{pts}" fill="none" stroke-width="1.5" stroke-linejoin="round"/></svg>')


def _ticks(lo, hi, n=4):
    import math
    span = hi - lo or 1
    step = 10 ** math.floor(math.log10(span / n))
    for m in (1, 2, 2.5, 5, 10):
        if span / (step * m) <= n:
            step *= m
            break
    t = math.ceil(lo / step) * step
    out = []
    while t <= hi + 1e-9:
        out.append(round(t, 10))
        t += step
    return out


def line(points, currency="", synthetic=False, W=760, H=260) -> Markup:
    """Interactive price chart; JS (static/app.js) adds the crosshair + tooltip."""
    if len(points) < 2:
        return Markup('<p class="empty">Price history appears after the first live market sync.</p>')
    pad_l, pad_r, pad_t, pad_b = 8, 56, 12, 26
    vals = [p for _, p in points]
    lo, hi = min(vals), max(vals)
    margin = (hi - lo) * 0.08 or 1
    lo, hi = lo - margin, hi + margin
    iw, ih = W - pad_l - pad_r, H - pad_t - pad_b
    X = lambda i: pad_l + i / (len(points) - 1) * iw
    Y = lambda v: pad_t + (1 - (v - lo) / (hi - lo)) * ih
    path = "M" + " L".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(vals))
    area = path + f" L{X(len(vals)-1):.1f},{pad_t+ih} L{pad_l},{pad_t+ih} Z"
    grid = []
    for t in _ticks(lo, hi):
        y = Y(t)
        lab = f"{t:,.0f}" if hi - lo > 20 else f"{t:,.2f}"
        grid.append(f'<line x1="{pad_l}" x2="{pad_l+iw}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>'
                    f'<text x="{W-pad_r+8}" y="{y+4:.1f}" class="axis">{lab}</text>')
    # month labels
    seen, xl = set(), []
    for i, (d, _) in enumerate(points):
        key = d[:7]
        if key not in seen and int(d[5:7]) % 3 == 1:
            seen.add(key)
            if X(i) < W - pad_r - 30:
                xl.append(f'<text x="{X(i):.1f}" y="{H-6}" class="axis">'
                          f'{dt.date.fromisoformat(d).strftime("%b %y")}</text>')
    up = vals[-1] >= vals[0]
    data = json.dumps({"d": [d for d, _ in points], "v": vals, "cur": currency,
                       "x0": pad_l, "iw": iw, "lo": lo, "hi": hi, "pt": pad_t, "ih": ih})
    note = '<p class="chart-note">Illustrative series (preview build) — replaced by exchange data on the first live sync.</p>' if synthetic else ""
    return Markup(
        f'<figure class="linechart {"up" if up else "down"}"><svg viewBox="0 0 {W} {H}" role="img" '
        f'aria-label="Share price, last {len(points)} sessions" data-series=\'{escape(data)}\'>'
        f'{"".join(grid)}{"".join(xl)}<path d="{area}" class="area"/><path d="{path}" class="line"/>'
        f'<g class="cross" visibility="hidden"><line class="cx" y1="{pad_t}" y2="{pad_t+ih}"/>'
        f'<circle r="4.5" class="cdot"/></g><rect class="hit" x="{pad_l}" y="0" width="{iw}" height="{H}" fill="transparent"/>'
        f'</svg><div class="ctip" hidden></div></figure>{note}')


def rank_line(hist, W=360, H=120) -> Markup:
    if len(hist) < 2:
        return Markup('<p class="empty">Rank history builds up with each daily update.</p>')
    ranks = [r for _, r in hist]
    lo, hi = max(min(ranks) - 2, 1), max(ranks) + 2
    pts = " ".join(f"{6 + i/(len(hist)-1)*(W-12):.1f},{8 + (r-lo)/(hi-lo)*(H-24):.1f}" for i, r in enumerate(ranks))
    return Markup(f'<svg class="rankline" viewBox="0 0 {W} {H}" role="img" aria-label="Rank history">'
                  f'<polyline points="{pts}" fill="none"/><text x="6" y="{H-2}" class="axis">{hist[0][0]}</text>'
                  f'<text x="{W-6}" y="{H-2}" class="axis" text-anchor="end">#{ranks[-1]} today</text></svg>')
