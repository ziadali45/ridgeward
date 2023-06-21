"""Commerce tour yield: empty seats priced, load exact."""

from commerce_support import commerce, group_row
from conftest import Cli
from tour_support import seed_booking, seed_tour_base


def test_tour_yield_two_guests_on_eight_seats(cli: Cli) -> None:
    seed_tour_base(cli)
    seed_booking(cli)
    report = commerce(cli, "tour-yield", "--from-on", "2026-01-10", "--to-on", "2026-01-10")
    powder = group_row(report, "POWDER")
    assert powder["departures"] == 1
    assert powder["capacity_seats"] == 8
    assert powder["live_guests"] == 2
    assert powder["load_bps"] == 2500
    assert powder["empty_seats"] == 6
    assert powder["empty_seat_value_cents"] == 150000
    assert powder["net_cents"] == 50000
    assert powder["net_per_seat_cents"] == 6250
    assert powder["net_per_guest_cents"] == 25000
