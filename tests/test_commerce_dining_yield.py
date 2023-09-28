"""Commerce dining yield: seat-days and covers as denominators."""

from commerce_support import commerce, group_row
from conftest import Cli
from dining_support import paid_steak_tab


def test_dining_yield_one_steak_tab_forty_seats(cli: Cli) -> None:
    paid_steak_tab(cli, "card")
    report = commerce(cli, "dining-yield", "--from-on", "2026-01-10", "--to-on", "2026-01-11")
    venue = group_row(report, "SUMMIT")
    assert venue["seats"] == 40
    assert venue["seat_days"] == 80
    assert venue["tabs"] == 1
    assert venue["covers"] == 4
    assert venue["total_cents"] == 4568
    assert venue["revenue_per_seat_day_cents"] == 57
    assert venue["revenue_per_cover_cents"] == 1142
    assert venue["covers_per_seat_day_x100"] == 5
    assert venue["comp_bps"] == 0
    assert report["attention"] == 0
