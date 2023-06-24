"""Commerce kids yield: siblings, room-days, net per place."""

from commerce_support import commerce, group_row
from conftest import Cli
from kids_support import seed_enrolment, seed_kids_base


def test_kids_yield_two_siblings_sixteen_places(cli: Cli) -> None:
    seed_kids_base(cli)
    seed_enrolment(cli)
    seed_enrolment(cli, "ENR-02", child="Leo Rey")
    report = commerce(
        cli, "kids-yield", "--from-on", "2026-01-01", "--to-on", "2026-01-31"
    )
    full = group_row(report, "FULL")
    assert full["enrolments"] == 2
    assert full["live"] == 2
    assert full["room_days"] == 1
    assert full["capacity_places"] == 16
    assert full["fill_bps"] == 1250
    assert full["price_cents"] == 20000
    assert full["discount_cents"] == 1000
    assert full["discount_bps"] == 500
    assert full["net_cents"] == 19000
    assert full["net_per_place_cents"] == 1188
    assert full["net_per_enrolment_cents"] == 9500
