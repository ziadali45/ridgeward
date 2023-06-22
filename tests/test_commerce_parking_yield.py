"""Commerce parking yield: space-days are the denominator."""

from commerce_support import commerce, group_row
from conftest import Cli
from parking_support import DAY, exit_at, seed_entry, seed_parking_base


def test_parking_yield_one_exit_ten_spaces(cli: Cli) -> None:
    seed_parking_base(cli)
    seed_entry(cli)
    exit_at(cli, "ENT-01", f"{DAY}T10:10")
    report = commerce(
        cli, "parking-yield", "--from-on", "2026-01-10", "--to-on", "2026-01-11"
    )
    lot = group_row(report, "LOT-A")
    assert lot["capacity"] == 10
    assert lot["space_days"] == 20
    assert lot["exits"] == 1
    assert lot["average_stay_minutes_x10"] == 1300
    assert lot["net_cents"] == 1000
    assert lot["net_per_space_day_cents"] == 50
    assert lot["exits_per_space_day_x100"] == 5
    assert report["days"] == 2
