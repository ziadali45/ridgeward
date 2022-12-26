"""Vehicle meter readings: exact, forward-only, audited."""

from __future__ import annotations

from conftest import Cli
from fleet_support import leaf_error, reading, seed_fleet_base, seed_vehicle


def test_reading_moves_both_meters_exactly(cli: Cli) -> None:
    seed_fleet_base(cli)
    moved = reading(cli, odometer_km="12150", engine_hours="2012")
    assert (moved["odometer_km"], moved["engine_hours"]) == (12150, 2012)
    shown = cli.ok("fleet", "vehicle-show", "CAT-01")
    assert (shown["odometer_km"], shown["engine_hours"]) == (12150, 2012)


def test_reading_moves_one_meter_and_keeps_the_other(cli: Cli) -> None:
    seed_fleet_base(cli)
    moved = reading(cli, "SM-01", engine_hours="415")
    assert (moved["odometer_km"], moved["engine_hours"]) == (3000, 415)


def test_reading_refuses_backwards_meters(cli: Cli) -> None:
    seed_fleet_base(cli)
    leaf_error(
        cli, "odometer_backwards", "vehicle-reading", "CAT-01", exit_code=2, odometer_km="11999"
    )
    leaf_error(
        cli, "engine_hours_backwards", "vehicle-reading", "CAT-01", exit_code=2, engine_hours="1999"
    )
    shown = cli.ok("fleet", "vehicle-show", "CAT-01")
    assert (shown["odometer_km"], shown["engine_hours"]) == (12000, 2000)


def test_reading_refuses_no_movement_and_no_meter(cli: Cli) -> None:
    seed_fleet_base(cli)
    leaf_error(
        cli,
        "no_changes",
        "vehicle-reading",
        "CAT-01",
        exit_code=2,
        odometer_km="12000",
        engine_hours="2000",
    )
    leaf_error(cli, "reading_required", "vehicle-reading", "CAT-01", exit_code=2)


def test_reading_refuses_retired_and_unknown_vehicles(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_vehicle(cli, "OLD-01", name="Old Cat")
    cli.ok("fleet", "vehicle-status", "OLD-01", "retired")
    leaf_error(cli, "vehicle_retired", "vehicle-reading", "OLD-01", engine_hours="2001")
    leaf_error(cli, "vehicle_not_found", "vehicle-reading", "NOPE-01", engine_hours="1")
