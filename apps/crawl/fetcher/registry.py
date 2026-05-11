from __future__ import annotations

from apps.core.enums import FetchMethodChoices
from apps.crawl.fetcher.httpx_fetcher import HttpxFetcher
from apps.crawl.fetcher.playwright_fetcher import PlaywrightFetcher

FETCHERS = {
    FetchMethodChoices.HTTPX: HttpxFetcher(),
    FetchMethodChoices.PLAYWRIGHT: PlaywrightFetcher(),
}


def get_fetcher(key: str):
    try:
        return FETCHERS[key]
    except KeyError as exc:
        raise KeyError(f"Unsupported fetcher: {key}") from exc
