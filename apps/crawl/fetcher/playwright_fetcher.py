from __future__ import annotations

from apps.crawl.fetcher.base import FetchResult


class PlaywrightFetcher:
    def __init__(self, *, timeout_ms: int = 30_000):
        self.timeout_ms = timeout_ms

    def fetch(self, url: str, *, method: str = "GET") -> FetchResult:
        if method.upper() != "GET":
            raise ValueError("PlaywrightFetcher only supports GET requests.")

        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError("playwright is not installed; install finwise-be[crawl].") from exc

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(url, wait_until="networkidle", timeout=self.timeout_ms)
            content = page.content().encode("utf-8")
            final_url = page.url
            browser.close()

        return FetchResult(
            url=url,
            final_url=final_url,
            status_code=200,
            content_type="text/html",
            body=content,
        )
