"""Grooming runs and fleet maintenance rules."""

from __future__ import annotations

from conftest import Cli, seed_member, seed_zone


def seed_cat(cli: Cli, code: str = "CAT-01", odometer: int = 12000) -> None:
    cli.ok(
        "fleet",
        "vehicle-add",
        code,
        "--name",
        "PistenBully 1",
        "--kind",
        "snowcat",
        "--odometer-km",
        str(odometer),
    )


def test_grooming_run_lifecycle_and_overlap(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    seed_cat(cli)
    run = cli.ok(
        "grooming",
        "run-add",
        "GR-01",
        "--zone",
        "T-01",
        "--planned-start",
        "2026-01-10T18:00",
        "--vehicle",
        "CAT-01",
        "--operator",
        "M-01",
    )
    assert isinstance(run, dict) and run["status"] == "planned"
    cli.ok(
        "grooming",
        "run-add",
        "GR-02",
        "--zone",
        "T-01",
        "--planned-start",
        "2026-01-10T20:00",
        "--vehicle",
        "CAT-01",
    )
    cli.ok("grooming", "run-advance", "GR-01", "in_progress", "--at", "2026-01-10T18:05")
    assert (
        cli.error("grooming", "run-advance", "GR-02", "in_progress", "--at", "2026-01-10T18:30")
        == "grooming_overlap"
    )
    assert (
        cli.error(
            "grooming",
            "run-advance",
            "GR-01",
            "completed",
            "--at",
            "2026-01-10T21:00",
            exit_code=2,
        )
        == "pass_count_required"
    )
    done = cli.ok(
        "grooming",
        "run-advance",
        "GR-01",
        "completed",
        "--at",
        "2026-01-10T21:00",
        "--pass-count",
        "3",
        "--fuel-litres-tenths",
        "450",
    )
    assert isinstance(done, dict) and done["pass_count"] == 3
    assert (
        cli.error("grooming", "run-advance", "GR-01", "in_progress") == "invalid_state_transition"
    )
    code, summary, _ = cli.json("grooming", "summary")
    assert code == 1  # the January run is stale against the real clock
    assert isinstance(summary, dict) and summary["completed_passes"] == 3


def test_grooming_rejects_wrong_zone_and_vehicle(cli: Cli) -> None:
    seed_zone(cli, "L-01", kind="lift")
    seed_zone(cli)
    cli.ok("fleet", "vehicle-add", "SM-01", "--name", "Sled", "--kind", "snowmobile")
    assert (
        cli.error(
            "grooming",
            "run-add",
            "GR-01",
            "--zone",
            "L-01",
            "--planned-start",
            "2026-01-10T18:00",
            exit_code=2,
        )
        == "zone_not_groomable"
    )
    assert (
        cli.error(
            "grooming",
            "run-add",
            "GR-01",
            "--zone",
            "T-01",
            "--planned-start",
            "2026-01-10T18:00",
            "--vehicle",
            "SM-01",
            exit_code=2,
        )
        == "vehicle_not_groomer"
    )
    plan = cli.ok(
        "grooming",
        "plan-set",
        "--zone",
        "T-01",
        "--weekday",
        "friday",
        "--target-time",
        "17:30",
        "--priority",
        "1",
    )
    assert isinstance(plan, dict) and plan["target_time"] == "17:30"
    assert (
        cli.error(
            "grooming",
            "plan-set",
            "--zone",
            "T-01",
            "--weekday",
            "friday",
            "--target-time",
            "25:00",
            exit_code=2,
        )
        == "invalid_time"
    )


def test_maintenance_due_and_completion(cli: Cli) -> None:
    seed_cat(cli)
    assert (
        cli.error(
            "fleet",
            "maintenance-schedule",
            "--vehicle",
            "CAT-01",
            "--kind",
            "service",
            exit_code=2,
        )
        == "maintenance_due_required"
    )
    record = cli.ok(
        "fleet",
        "maintenance-schedule",
        "--vehicle",
        "CAT-01",
        "--kind",
        "safety_check",
        "--due-odometer-km",
        "12000",
    )
    assert isinstance(record, dict)
    code, due, _ = cli.json("fleet", "maintenance-due", "--within-days", "0")
    assert code == 1
    assert isinstance(due, list) and due[0]["overdue"] is True
    done = cli.ok(
        "fleet",
        "maintenance-complete",
        str(record["id"]),
        "--cost-cents",
        "45000",
        "--odometer-km",
        "12050",
    )
    assert isinstance(done, dict) and done["cost_cents"] == 45000
    assert (
        cli.error("fleet", "maintenance-complete", str(record["id"]), "--cost-cents", "1")
        == "maintenance_not_scheduled"
    )
    vehicle = cli.ok("fleet", "vehicle-show", "CAT-01")
    assert isinstance(vehicle, dict) and vehicle["odometer_km"] == 12050


def test_fuel_log_odometer_only_moves_forward(cli: Cli) -> None:
    seed_cat(cli)
    entry = cli.ok(
        "fleet",
        "fuel-log",
        "--vehicle",
        "CAT-01",
        "--litres-tenths",
        "800",
        "--odometer-km",
        "12100",
        "--cost-cents",
        "9600",
        "--at",
        "2026-01-10T07:00",
    )
    assert isinstance(entry, dict) and entry["litres_tenths"] == 800
    assert (
        cli.error(
            "fleet",
            "fuel-log",
            "--vehicle",
            "CAT-01",
            "--litres-tenths",
            "100",
            "--odometer-km",
            "12000",
            "--cost-cents",
            "1200",
            exit_code=2,
        )
        == "odometer_backwards"
    )
    cli.ok("fleet", "vehicle-status", "CAT-01", "retired")
    assert cli.error("fleet", "vehicle-status", "CAT-01", "in_service") == "vehicle_retired"
    summary = cli.ok("fleet", "summary")
    assert isinstance(summary, dict) and summary["fuel_cost_cents"] == 9600
