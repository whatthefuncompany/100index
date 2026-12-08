"""Small HTTP helper: retries, polite rate limiting, JSON/text decoding. Stdlib only."""
from __future__ import annotations

import gzip
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("100index.net")

DEFAULT_UA = os.environ.get(
    "INDEX_USER_AGENT", "100index-data-pipeline/1.0 (+https://100index.com/methodology.html)"
)
_last_call: dict[str, float] = {}


def _throttle(host: str, min_interval: float) -> None:
    wait = _last_call.get(host, 0) + min_interval - time.time()
    if wait > 0:
        time.sleep(wait)
    _last_call[host] = time.time()


def get(url: str, params: dict | None = None, headers: dict | None = None,
        min_interval: float = 0.25, retries: int = 3, timeout: int = 30) -> bytes:
    if params:
        url = f"{url}{'&' if '?' in url else '?'}{urllib.parse.urlencode(params)}"
    host = urllib.parse.urlparse(url).netloc
    hdrs = {"User-Agent": DEFAULT_UA, "Accept-Encoding": "gzip"}
    hdrs.update(headers or {})
    last_err: Exception | None = None
    for attempt in range(retries):
        _throttle(host, min_interval)
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return body
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (400, 401, 403, 404):
                break  # not retryable
            time.sleep(2 ** attempt * (5 if e.code == 429 else 1))
        except Exception as e:  # network, timeout
            last_err = e
            time.sleep(2 ** attempt)
    raise RuntimeError(f"GET {url} failed: {last_err}")


def get_json(url: str, **kw):
    return json.loads(get(url, **kw).decode("utf-8"))


def get_text(url: str, **kw) -> str:
    return get(url, **kw).decode("utf-8", errors="replace")
