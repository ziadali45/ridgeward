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


def test_receivables_ageing_lodge_balance_and_open_tab(cli: Cli) -> None:
    from conftest import flags
    from dining_support import DAY, dining_ok, seed_dining_base, seed_tab
    from lodge_support import cancel_reservation

    seed_lodge_base(cli)
    seed_reservation(cli, "RES-03")
    cancel_reservation(cli, "RES-03", at="2026-01-09T09:00")
    seed_dining_base(cli)
    seed_tab(cli)
    dining_ok(cli, "tab-item-add", *flags(tab="TAB-01", item="STEAK"))
    report = commerce(cli, "receivables-ageing", "--as-of", "2026-05-01", expected=1)
    items = report["items"]
    assert isinstance(items, list)
    by_code = {item["code"]: item for item in items if isinstance(item, dict)}
    assert by_code["RES-03"]["balance_cents"] == 9999
    assert by_code["RES-03"]["bucket"] == "91_plus"
    assert by_code["TAB-01"]["balance_cents"] == 4568
    assert by_code["TAB-01"]["age_days"] == 111
    totals = report["totals"]
    assert isinstance(totals, dict)
    assert totals["items"] == 2
    assert totals["balance_cents"] == 14567
    assert report["attention"] == 2
    assert DAY == "2026-01-10"
