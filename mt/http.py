"""Polite HTTP client: browser-like headers, rate limit, retry with backoff."""
from __future__ import annotations

import time

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
NO_RETRY = {400, 401, 403, 404, 410}


class Http:
    def __init__(self, min_interval: float = 0.5, retries: int = 3, timeout: float = 60,
                 headers: dict | None = None):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, **(headers or {})})
        self.min_interval = min_interval
        self.retries = retries
        self.timeout = timeout
        self._last = 0.0

    def get(self, url: str, **kw) -> requests.Response:
        for attempt in range(self.retries + 1):
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                r = self.session.get(url, timeout=self.timeout, **kw)
                r.raise_for_status()
                return r
            except requests.RequestException as e:
                status = getattr(getattr(e, "response", None), "status_code", None)
                if attempt == self.retries or status in NO_RETRY:
                    raise
                time.sleep(2 ** attempt)
        raise AssertionError("unreachable")
