"""Commerce pipeline: service months, zero months stated."""

from banquet_support import seed_banquet_base
from banquet_support import seed_booking as seed_banquet_booking
from commerce_support import commerce
from conftest import Cli
from lodge_support import seed_lodge_base, seed_reservation


def test_pipeline_lodge_january_banquet_september(cli: Cli) -> None:
    seed_lodge_base(cli)
    seed_reservation(cli)
    seed_banquet_base(cli)
    seed_banquet_booking(cli)
    report = commerce(cli, "pipeline", "--as-of", "2026-01-01", "--months", "12", expected=1)
    rows = report["rows"]
    assert isinstance(rows, list)
    assert [(row["month"], row["area"]) for row in rows if isinstance(row, dict)] == [
        ("2026-01", "lodge"),
        ("2026-09", "banquet"),
    ]
    lodge = rows[0]
    assert isinstance(lodge, dict)
    assert lodge["total_cents"] == 19998
    assert lodge["paid_cents"] == 5000
    assert lodge["balance_cents"] == 14998
    month_totals = report["month_totals"]
    assert isinstance(month_totals, list) and len(month_totals) == 12
    assert month_totals[1]["total_cents"] == 0
    totals = report["totals"]
    assert isinstance(totals, dict)
    assert totals["bookings"] == 2
    assert totals["total_cents"] == 1763743
    assert report["attention"] == 10
