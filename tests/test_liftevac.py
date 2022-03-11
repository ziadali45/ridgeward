"""Lift evacuation: plan rules, chair accounting, completion gate."""

from __future__ import annotations

from conftest import Cli, seed_member, seed_zone


def seed_evacuation(cli: Cli) -> None:
    seed_zone(cli, "L-01", kind="lift")
    seed_member(cli, "M-01", certs=("patrol", "first_aid", "lift_evacuation"))
    cli.ok(
        "lift",
        "plan-add",
        "PLAN-01",
        "--zone",
        "L-01",
        "--name",
        "Summit Lift",
        "--chairs",
        "3",
        "--seats-per-chair",
        "4",
    )
    cli.ok(
        "lift",
        "start",
        "EVAC-01",
        "--plan",
        "PLAN-01",
        "--lead",
        "M-01",
        "--started-at",
        "2026-12-23T09:00:00",
    )


def test_plan_requires_a_lift_zone(cli: Cli) -> None:
    seed_zone(cli, "T-01", kind="trail")
    error = cli.error(
        "lift",
        "plan-add",
        "PLAN-01",
        "--zone",
        "T-01",
        "--name",
        "Wrong",
        "--chairs",
        "10",
        exit_code=2,
    )
    assert error == "zone_not_lift"


def test_lead_needs_lift_evacuation_certification(cli: Cli) -> None:
    seed_zone(cli, "L-01", kind="lift")
    seed_member(cli, "M-02", role="patroller", certs=("patrol",))
    cli.ok("lift", "plan-add", "PLAN-01", "--zone", "L-01", "--name", "Summit", "--chairs", "3")
    error = cli.error("lift", "start", "EVAC-01", "--plan", "PLAN-01", "--lead", "M-02")
    assert error == "certification_not_valid"


def test_chair_accounting_and_completion_gate(cli: Cli) -> None:
    seed_evacuation(cli)
    # A second event on the same plan cannot run concurrently.
    assert (
        cli.error("lift", "start", "EVAC-02", "--plan", "PLAN-01", "--lead", "M-01")
        == "evacuation_in_progress"
    )
    batch = cli.ok(
        "lift",
        "batch",
        "EVAC-01",
        "--chair",
        "1",
        "--evacuees",
        "3",
        "--lowered-at",
        "2026-12-23T09:10:00",
    )
    assert batch["event"]["chairs_cleared"] == 1
    assert batch["event"]["chairs_remaining"] == 2
    assert batch["event"]["progress_percent"] == 33.3
    assert batch["event"]["evacuees_lowered"] == 3
    assert batch["event"]["max_evacuees"] == 12

    # Each chair is accounted for exactly once.
    assert (
        cli.error("lift", "batch", "EVAC-01", "--chair", "1", "--evacuees", "0")
        == "duplicate_chair"
    )
    assert (
        cli.error("lift", "batch", "EVAC-01", "--chair", "4", "--evacuees", "0", exit_code=2)
        == "out_of_range"
    )
    assert (
        cli.error("lift", "batch", "EVAC-01", "--chair", "2", "--evacuees", "5", exit_code=2)
        == "out_of_range"
    )
    # Completion is refused while chairs remain unaccounted for.
    assert cli.error("lift", "advance", "EVAC-01", "completed") == "chairs_remaining"

    cli.ok("lift", "batch", "EVAC-01", "--chair", "2", "--evacuees", "0")
    cli.ok("lift", "batch", "EVAC-01", "--chair", "3", "--evacuees", "2")
    done = cli.ok("lift", "advance", "EVAC-01", "completed", "--at", "2026-12-23T10:00:00")
    assert done["status"] == "completed"
    assert done["chairs_remaining"] == 0
    assert done["progress_percent"] == 100.0
    assert done["evacuees_lowered"] == 5

    summary = cli.ok("lift", "summary")
    assert summary == {
        "events_by_status": {"completed": 1},
        "total_evacuees_lowered": 5,
        "total_chairs_cleared": 3,
    }
