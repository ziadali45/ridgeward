"""Commerce cancellation: lost cohorts and fee recovery exact."""

from commerce_support import area_row, commerce
from conftest import Cli
from lodge_support import cancel_reservation, seed_lodge_base, seed_reservation

JAN = ("--from-on", "2026-01-01", "--to-on", "2026-01-31")


def test_cancellation_lodge_tiers_fee_recovery(cli: Cli) -> None:
    seed_lodge_base(cli)
    seed_reservation(cli)
    cancel_reservation(cli, "RES-01", at="2026-01-03T09:00")
    seed_reservation(cli, "RES-02")
    cancel_reservation(cli, "RES-02", at="2026-01-07T09:00")
    seed_reservation(cli, "RES-03")
    report = commerce(cli, "cancellation", *JAN, expected=1)
    lodge = area_row(report, "lodge")
    assert lodge["bookings"] == 3
    assert lodge["cancelled"] == 2
    assert lodge["no_shows"] == 0
    assert lodge["lost_bps"] == 6667
    assert lodge["fee_cents"] == 5000
    assert lodge["refund_cents"] == 5000
    assert lodge["fee_recovery_bps"] == 5000
    assert lodge["over_threshold"] is True
    assert report["attention"] == 1
    lenient = commerce(cli, "cancellation", *JAN, "--threshold-bps", "6667")
    assert lenient["attention"] == 0
    assert area_row(lenient, "rentals")["basis"] == "none"
