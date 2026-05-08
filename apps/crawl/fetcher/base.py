from dataclasses import dataclass
from typing import Protocol


@dataclass
class FetchResult:
    url: str
    final_url: str
    status_code: int
    content_type: str
    body: bytes


class Fetcher(Protocol):
    def fetch(self, url: str, *, method: str = "GET") -> FetchResult: ...
