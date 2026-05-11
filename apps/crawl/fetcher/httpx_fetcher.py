from __future__ import annotations

import httpx

from apps.crawl.fetcher.base import FetchResult


class HttpxFetcher:
    def __init__(self, *, timeout: float = 30.0):
        self.timeout = timeout

    def fetch(self, url: str, *, method: str = "GET") -> FetchResult:
        response = httpx.request(method, url, follow_redirects=True, timeout=self.timeout)
        response.raise_for_status()
        return FetchResult(
            url=url,
            final_url=str(response.url),
            status_code=response.status_code,
            content_type=response.headers.get("content-type", "application/octet-stream").split(";")[0],
            body=response.content,
        )
