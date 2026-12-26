"""A small on-disk cache and polite retries for the lookups, so checking the same thesis again is quick and doesn't
ask Crossref, DataCite or OpenAlex the same thing twice. Only GET answers of 200 and 404 are kept."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import httpx

MAX_AGE = 7 * 24 * 3600  # a week: retractions are added over time, so answers shouldn't be kept for ever
RETRY = (429, 502, 503, 504)


def default_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(os.environ.get("ZEQER_CHECK_CACHE") or Path(base) / "zeqer-check")


class EnvTransport(httpx.BaseTransport):
    """The network, set up the way a plain httpx client is: proxy and certificate settings from the environment
    (HTTPS_PROXY, SSL_CERT_FILE) are honoured, which a bare HTTPTransport would ignore."""

    def __init__(self):
        self.client = httpx.Client(timeout=20)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        return self.client.send(request)

    def close(self):
        self.client.close()


class Transport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport, folder: Path | None, tries: int = 3, sleep=time.sleep):
        self.inner, self.folder, self.tries, self.sleep = inner, folder, tries, sleep

    def _path(self, request: httpx.Request) -> Path | None:
        if self.folder is None or request.method != "GET":
            return None
        return self.folder / (hashlib.sha256(str(request.url).encode()).hexdigest() + ".json")

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = self._path(request)
        if path and path.exists() and time.time() - path.stat().st_mtime < MAX_AGE:
            saved = json.loads(path.read_text())
            return httpx.Response(saved["status"], content=saved["body"].encode(), request=request,
                                  headers={"content-type": "application/json"})
        for attempt in range(self.tries):
            response = self.inner.handle_request(request)
            if response.status_code not in RETRY or attempt == self.tries - 1:
                break
            wait = response.headers.get("retry-after", "")
            response.close()
            self.sleep(min(float(wait) if wait.replace(".", "", 1).isdigit() else 2**attempt, 30))
        if path and response.status_code in (200, 404):
            body = response.read().decode("utf-8", errors="replace")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"status": response.status_code, "body": body}))
        return response

    def close(self):
        self.inner.close()
