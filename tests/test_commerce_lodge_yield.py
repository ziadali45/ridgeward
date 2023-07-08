"""Commerce lodge yield: ADR and RevPAR against real capacity."""

from commerce_support import commerce, group_row
from conftest import Cli
from lodge_support import seed_lodge_base, seed_reservation


def test_lodge_yield_two_rooms_one_stay(cli: Cli) -> None:
    seed_lodge_base(cli)
    seed_reservation(cli)
    report = commerce(cli, "lodge-yield", "--from-on", "2026-01-10", "--to-on", "2026-01-11")
    prop = group_row(report, "PROP-01")
    assert prop["rooms"] == 2
    assert prop["available_nights"] == 4
    assert prop["sold_nights"] == 2
    assert prop["guest_nights"] == 4
    assert prop["room_cents"] == 19998
    assert prop["occupancy_bps"] == 5000
    assert prop["adr_cents"] == 9999
    assert prop["revpar_cents"] == 5000
    assert prop["per_guest_night_cents"] == 5000
    assert report["days"] == 2
    clipped = commerce(cli, "lodge-yield", "--from-on", "2026-01-11", "--to-on", "2026-01-11")
    one = group_row(clipped, "PROP-01")
    assert one["sold_nights"] == 1
    assert one["room_cents"] == 9999
    assert one["available_nights"] == 2


def test_lodge_yield_requires_both_window_ends(cli: Cli) -> None:
    assert cli.validation_error("commerce", "lodge-yield", "--from-on", "2026-01-10") == (
        "window_required"
    )
