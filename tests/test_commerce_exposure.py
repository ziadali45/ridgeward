"""Commerce deposit exposure: shortfalls exact where ledgers exist."""

from banquet_support import seed_banquet_base
from banquet_support import seed_booking as seed_banquet_booking
from commerce_support import area_row, commerce
from conftest import Cli
from lodge_support import seed_lodge_base, seed_reservation


def test_deposit_exposure_lodge_and_banquet_unpaid(cli: Cli) -> None:
    seed_lodge_base(cli)
    seed_reservation(cli)
    seed_banquet_base(cli)
    seed_banquet_booking(cli)
    report = commerce(cli, "deposit-exposure", "--as-of", "2026-01-01", expected=1)
    lodge = area_row(report, "lodge")
    assert lodge["bookings"] == 1
    assert lodge["total_cents"] == 19998
    assert lodge["paid_cents"] == 5000
    assert lodge["deposit_shortfall_cents"] == 0
    banquet = area_row(report, "banquet")
    assert banquet["bookings"] == 1
    assert banquet["total_cents"] == 1743745
    assert banquet["paid_cents"] == 0
    assert banquet["deposit_shortfall_cents"] == 435936
    assert banquet["coverage_bps"] == 0
    assert area_row(report, "spa")["basis"] == "no_payment_ledger"
    assert report["attention"] == 1
