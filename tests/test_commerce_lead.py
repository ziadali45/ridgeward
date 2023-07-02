"""Commerce lead time: service less booked, exact days."""

from datetime import UTC, date, datetime

from banquet_support import seed_banquet_base, seed_booking
from commerce_support import area_row, commerce
from conftest import Cli
from ticketing_support import seed_ticket_base, sell_pass


def test_lead_time_ticket_sale_to_validity(cli: Cli) -> None:
    seed_ticket_base(cli)
    sell_pass(cli)
    report = commerce(
        cli, "lead-time", "--from-on", "2026-01-01", "--to-on", "2026-01-31"
    )
    ticket = area_row(report, "ticketing")
    assert ticket["bookings"] == 1
    assert ticket["average_lead_days_x10"] == 50
    assert ticket["median_lead_days_x10"] == 50
    assert ticket["min_lead_days"] == 5
    assert ticket["max_lead_days"] == 5
    assert ticket["buckets"] == [
        {"bucket": "same_day", "count": 0},
        {"bucket": "1_7", "count": 1},
        {"bucket": "8_30", "count": 0},
        {"bucket": "31_90", "count": 0},
        {"bucket": "91_plus", "count": 0},
    ]
    assert report["attention"] == 0


def test_lead_time_banquet_from_creation(cli: Cli) -> None:
    seed_banquet_base(cli)
    seed_booking(
        cli, starts_at="2027-09-12T16:00", ends_at="2027-09-12T23:00"
    )
    expected = (date(2027, 9, 12) - datetime.now(UTC).date()).days
    report = commerce(
        cli, "lead-time", "--from-on", "2027-09-01", "--to-on", "2027-09-30"
    )
    banquet = area_row(report, "banquet")
    assert banquet["bookings"] == 1
    assert banquet["min_lead_days"] == expected
    assert banquet["max_lead_days"] == expected
