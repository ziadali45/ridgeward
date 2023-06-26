"""Commerce guest impact: SLA, satisfaction, recovery, groups."""

from commerce_support import commerce, group_row
from conftest import Cli
from guest_support import (
    close_scored,
    respond,
    seed_feedback,
    seed_group,
    seed_guest_base,
    seed_lost,
)


def test_guest_impact_feedback_lost_and_group(cli: Cli) -> None:
    seed_guest_base(cli)
    seed_feedback(cli)
    respond(cli, "FB-01", "2026-01-10T10:30", "Lift team called the guest")
    close_scored(cli, "FB-01", "2026-01-11T08:00", "4")
    seed_lost(cli)
    seed_group(cli)
    january = commerce(
        cli, "guest-impact", "--from-on", "2026-01-01", "--to-on", "2026-01-31"
    )
    lifts = group_row(january, "lifts")
    assert lifts["feedback"] == 1
    assert lifts["closed"] == 1
    assert lifts["closure_bps"] == 10000
    assert lifts["satisfaction_x100"] == 400
    assert lifts["response_breaches"] == 0
    lost = january["lost_property"]
    assert isinstance(lost, dict)
    assert lost["found"] == 1
    assert lost["recovered"] == 0
    assert january["attention"] == 0
    visits = commerce(
        cli, "guest-impact", "--from-on", "2027-01-01", "--to-on", "2027-01-31"
    )
    group = visits["group_visits"]
    assert isinstance(group, dict)
    assert group["visits"] == 1
    assert group["headcount"] == 21
    assert group["total_cents"] == 42000
    assert group["per_head_cents"] == 2000
