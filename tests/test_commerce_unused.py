"""Commerce unused value: instruments guests hold unspent."""

from commerce_support import commerce, group_row
from conftest import Cli
from loyalty_support import earn_points, seed_programme
from spa_support import seed_package, seed_spa_base
from ticketing_support import seed_ticket_base, sell_pass


def test_unused_value_points_and_sessions(cli: Cli) -> None:
    seed_programme(cli)
    earn_points(cli, "EARN-01", "1000", "2026-01-10")
    seed_spa_base(cli)
    seed_package(cli)
    seed_ticket_base(cli)
    sell_pass(cli, product="POINTS20")
    report = commerce(cli, "unused-value", "--as-of", "2026-02-01")
    loyalty = group_row(report, "loyalty_points")
    assert loyalty["units"] == 1000
    assert loyalty["value_cents"] == 1000
    ticket = group_row(report, "ticket_points")
    assert ticket["units"] == 20
    assert ticket["value_cents"] == 20
    spa = group_row(report, "spa_sessions")
    assert spa["units"] == 5
    assert spa["value_cents"] == 40000
    assert group_row(report, "parking_permits")["units"] == 0
    totals = report["totals"]
    assert isinstance(totals, dict)
    assert totals["value_cents"] == 41020
    assert report["attention"] == 0
