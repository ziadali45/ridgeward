"""Commerce rental yield: periods against item-days."""

from commerce_support import commerce, group_row
from conftest import Cli
from school_support import seed_rental, seed_school_base


def test_rental_yield_late_ski_return(cli: Cli) -> None:
    seed_school_base(cli)
    seed_rental(cli)
    cli.ok("school", "rental-in", "RNT-01", "--in-at", "2026-01-16T09:00")
    report = commerce(
        cli, "rental-yield", "--from-on", "2026-01-15", "--to-on", "2026-01-16"
    )
    skis = group_row(report, "skis")
    assert skis["items"] == 1
    assert skis["item_days"] == 2
    assert skis["rentals_returned"] == 1
    assert skis["periods"] == 2
    assert skis["total_cents"] == 5000
    assert skis["utilisation_bps"] == 10000
    assert skis["net_per_item_day_cents"] == 2500
    assert skis["damage_bps"] == 0
    assert group_row(report, "helmet")["rentals_returned"] == 0
    assert report["attention"] == 0
