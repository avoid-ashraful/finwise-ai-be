import pytest

from apps.catalog.factories import BankFactory
from apps.crawl.discovery.schedule_charge_finder import discover_schedule_charge_candidates
from apps.sources.models import ScheduleChargeURLCandidate


@pytest.mark.django_db
class TestScheduleChargeFinder:
    def test_discover_schedule_charge_candidates_creates_scored_candidates(self):
        bank = BankFactory(slug="ebl")
        html = b'''
            <html><body>
                <a href="/cards/schedule-of-charges.pdf">Schedule of charges</a>
                <a href="/docs/reward-program.pdf">Reward program</a>
            </body></html>
        '''

        candidates = discover_schedule_charge_candidates(
            bank=bank,
            discovery_url="https://www.ebl.com.bd/cards",
            html=html,
        )

        assert [candidate.candidate_url for candidate in candidates] == [
            "https://www.ebl.com.bd/cards/schedule-of-charges.pdf"
        ]
        stored = ScheduleChargeURLCandidate.objects.get(bank=bank)
        assert stored.discovered_in_url == "https://www.ebl.com.bd/cards"
        assert float(stored.score) > 0.5

    def test_discover_schedule_charge_candidates_is_idempotent(self):
        bank = BankFactory(slug="ebl")
        html = b'<a href="/cards/schedule-of-charges.pdf">Schedule of charges</a>'

        discover_schedule_charge_candidates(
            bank=bank,
            discovery_url="https://www.ebl.com.bd/cards",
            html=html,
        )
        discover_schedule_charge_candidates(
            bank=bank,
            discovery_url="https://www.ebl.com.bd/cards",
            html=html,
        )

        assert ScheduleChargeURLCandidate.objects.count() == 1
