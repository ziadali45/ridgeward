"""Commerce spa yield: turnaround is booked time, shifts clip."""

from commerce_support import commerce, group_row
from conftest import Cli
from spa_support import confirm_booking, seed_booking, seed_spa_base


def test_spa_yield_one_massage_on_eight_hour_shift(cli: Cli) -> None:
    seed_spa_base(cli)
    seed_booking(cli)
    confirm_booking(cli)
    report = commerce(cli, "spa-yield", "--from-on", "2026-01-10", "--to-on", "2026-01-10")
    therapist = group_row(report, "TH-01")
    assert therapist["shift_minutes"] == 480
    assert therapist["booked_minutes"] == 75
    assert therapist["bookings"] == 1
    assert therapist["net_cents"] == 9999
    assert therapist["utilisation_bps"] == 1563
    assert therapist["net_per_shift_hour_cents"] == 1250
    assert therapist["net_per_booked_hour_cents"] == 7999
    assert report["attention"] == 0
