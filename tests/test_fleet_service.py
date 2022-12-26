"""Service schedules: intervals, baselines, derived due state."""

from __future__ import annotations

from conftest import Cli
from fleet_support import leaf_answer, leaf_error, leaf_ok, reading, seed_fleet_base, seed_schedule


def test_schedule_derives_next_due_from_baseline(cli: Cli) -> None:
    seed_fleet_base(cli)
    made = seed_schedule(cli)
    assert (made["last_hours"], made["next_due_hours"]) == (2000, 2250)
    assert (made["remaining_hours"], made["state"]) == (250, "ok")
    assert made["next_due_km"] is None and made["remaining_km"] is None


def test_schedule_state_moves_with_the_meters(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_schedule(cli)
    reading(cli, engine_hours="2230")
    soon = leaf_ok(cli, "service-list", state="due_soon")
    assert [(row["code"], row["remaining_hours"]) for row in soon] == [("SVC-OIL", 20)]
    reading(cli, engine_hours="2250")
    over = leaf_ok(cli, "service-list", state="overdue")
    assert [(row["code"], row["remaining_hours"]) for row in over] == [("SVC-OIL", 0)]
    assert leaf_ok(cli, "service-list", state="ok") == []


def test_schedule_km_interval_trips_on_its_own(cli: Cli) -> None:
    seed_fleet_base(cli)
    made = seed_schedule(
        cli, "SVC-TRACK", kind="track_tension", interval_hours=None, interval_km="1000"
    )
    assert (made["last_km"], made["next_due_km"], made["remaining_km"]) == (12000, 13000, 1000)
    reading(cli, odometer_km="12600")
    rows = leaf_ok(cli, "service-list", vehicle="CAT-01", kind="track_tension")
    assert (rows[0]["remaining_km"], rows[0]["state"]) == (400, "due_soon")


def test_schedule_refusals(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_schedule(cli)
    leaf_error(
        cli,
        "duplicate_service_schedule",
        "service-add",
        "SVC-OIL-2",
        vehicle="CAT-01",
        kind="engine_oil",
        interval_hours="100",
    )
    leaf_error(
        cli,
        "service_interval_required",
        "service-add",
        "SVC-X",
        exit_code=2,
        vehicle="CAT-01",
        kind="brakes",
    )
    leaf_error(
        cli,
        "baseline_ahead",
        "service-add",
        "SVC-Y",
        exit_code=2,
        vehicle="CAT-01",
        kind="brakes",
        interval_hours="100",
        last_hours="2001",
    )
    leaf_error(
        cli,
        "vehicle_not_found",
        "service-add",
        "SVC-Z",
        vehicle="NOPE-01",
        kind="brakes",
        interval_hours="100",
    )


def test_complete_advances_baseline_and_meters(cli: Cli) -> None:
    from fleet_support import TODAY

    seed_fleet_base(cli)
    seed_schedule(cli)
    reading(cli, engine_hours="2240", odometer_km="12400")
    done = leaf_ok(
        cli, "service-complete", "SVC-OIL", cost_cents="45000", done_on=TODAY, engine_hours="2245"
    )
    assert (done["last_hours"], done["next_due_hours"], done["state"]) == (2245, 2495, "ok")
    assert (done["cost_cents"], done["done_on"]) == (45000, TODAY)
    shown = cli.ok("fleet", "vehicle-show", "CAT-01")
    assert (shown["odometer_km"], shown["engine_hours"]) == (12400, 2245)


def test_complete_refusals(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_schedule(cli)
    leaf_error(
        cli,
        "odometer_backwards",
        "service-complete",
        "SVC-OIL",
        exit_code=2,
        cost_cents="100",
        odometer_km="11000",
    )
    leaf_error(cli, "service_schedule_not_found", "service-complete", "SVC-NOPE", cost_cents="100")
    leaf_error(
        cli,
        "date_in_future",
        "service-complete",
        "SVC-OIL",
        exit_code=2,
        cost_cents="100",
        done_on="2999-01-01",
    )


def test_service_due_exits_one_only_when_attention(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_schedule(cli)
    seed_schedule(cli, "SVC-HYD", kind="hydraulics", interval_hours="100")
    assert leaf_answer(cli, 0, "service-due") == []
    reading(cli, engine_hours="2110")
    due = leaf_answer(cli, 1, "service-due")
    assert [(row["code"], row["state"], row["remaining_hours"]) for row in due] == [
        ("SVC-HYD", "overdue", -10)
    ]
    reading(cli, engine_hours="2230")
    due = leaf_answer(cli, 1, "service-due", vehicle="CAT-01")
    assert [row["code"] for row in due] == ["SVC-HYD", "SVC-OIL"]
    assert leaf_answer(cli, 0, "service-due", vehicle="SM-01") == []
