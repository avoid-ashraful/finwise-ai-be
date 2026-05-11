from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from html.parser import HTMLParser
from urllib.parse import urljoin

from apps.sources.models import ScheduleChargeURLCandidate


class _AnchorParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._current_href = ""
        self._parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        self._current_href = dict(attrs).get("href", "")
        self._parts = []

    def handle_data(self, data):
        if self._current_href:
            self._parts.append(data)

    def handle_endtag(self, tag):
        if tag.lower() != "a" or not self._current_href:
            return
        self.links.append((self._current_href, " ".join(part.strip() for part in self._parts if part.strip())))
        self._current_href = ""
        self._parts = []


@dataclass
class CandidateScore:
    url: str
    score: Decimal
    anchor_text: str


def discover_schedule_charge_candidates(*, bank, discovery_url: str, html: bytes) -> list[ScheduleChargeURLCandidate]:
    parser = _AnchorParser()
    parser.feed(html.decode("utf-8", errors="ignore"))

    winners: list[ScheduleChargeURLCandidate] = []
    for href, anchor_text in parser.links:
        absolute_url = urljoin(discovery_url, href)
        score = _score_candidate(url=absolute_url, anchor_text=anchor_text)
        if score <= Decimal("0.50"):
            continue
        candidate, _ = ScheduleChargeURLCandidate.objects.update_or_create(
            bank=bank,
            candidate_url=absolute_url,
            defaults={
                "discovered_in_url": discovery_url,
                "score": score,
            },
        )
        winners.append(candidate)

    return sorted(winners, key=lambda candidate: candidate.score, reverse=True)


def _score_candidate(*, url: str, anchor_text: str) -> Decimal:
    haystack = f"{url} {anchor_text}".lower()
    score = Decimal("0.0")
    if ".pdf" in haystack:
        score += Decimal("0.35")
    if "schedule" in haystack:
        score += Decimal("0.30")
    if "charge" in haystack or "charges" in haystack:
        score += Decimal("0.25")
    if "tariff" in haystack or "fee" in haystack:
        score += Decimal("0.15")
    return min(score, Decimal("1.0"))
