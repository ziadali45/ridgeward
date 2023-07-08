"""Commerce banquet conversion: decided bookings carry the rate."""

from banquet_support import confirm_booking, ready_booking, seed_banquet_base, seed_booking
from commerce_support import commerce, group_row
from conftest import Cli

SEPT = ("--from-on", "2026-09-01", "--to-on", "2026-09-30")


def test_banquet_conversion_one_confirmed_one_enquiry(cli: Cli) -> None:
    seed_banquet_base(cli)
    ready_booking(cli)
    confirm_booking(cli)
    seed_booking(
        cli, "BK-02", starts_at="2026-09-19T16:00", ends_at="2026-09-19T23:00"
    )
    report = commerce(cli, "banquet-conversion", *SEPT)
    wedding = group_row(report, "wedding")
    assert wedding["bookings"] == 2
    assert wedding["enquiries"] == 1
    assert wedding["confirmed"] == 1
    assert wedding["converted"] == 1
    assert wedding["conversion_bps"] == 10000
    assert wedding["enquiry_bps"] == 5000
    assert wedding["average_guests_x10"] == 1210
    assert wedding["average_total_cents"] == 1743745
    assert wedding["live_paid_cents"] == 435936
    assert wedding["live_total_cents"] == 3487490
    assert wedding["deposit_coverage_bps"] == 1250
    assert report["attention"] == 0
    by_space = commerce(cli, "banquet-conversion", "--by", "space", *SEPT)
    assert group_row(by_space, "HALL-01")["bookings"] == 2
