"""Commerce event fill: confirmed entries against capacity."""

from commerce_support import commerce, group_row
from conftest import Cli
from event_support import enter_seniors, open_event, seed_event_base


def test_event_fill_two_of_three_places(cli: Cli) -> None:
    seed_event_base(cli)
    open_event(cli)
    enter_seniors(cli, 2)
    report = commerce(
        cli, "event-fill", "--from-on", "2026-02-01", "--to-on", "2026-02-28"
    )
    race = group_row(report, "RACE-01")
    assert race["capacity"] == 3
    assert race["entries"] == 2
    assert race["confirmed"] == 2
    assert race["fill_bps"] == 6667
    assert race["seats_left"] == 1
    assert race["fee_due_cents"] == 5000
    assert race["fee_paid_cents"] == 5000
    assert race["collection_bps"] == 10000
    assert race["net_cents"] == 5000
    assert race["net_per_capacity_cents"] == 1667
    assert report["attention"] == 0
