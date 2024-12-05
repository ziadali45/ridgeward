"""Grooming runs: lifecycle, overlap, zone and vehicle rules."""

from conftest import Cli, flags, seed_zone


def seed_cat(cli: Cli, code: str = "CAT-01", odometer: int = 12000) -> None:
    cli.ok(
        "fleet",
        "vehicle-add",
        code,
        *flags(name="PistenBully 1", kind="snowcat", odometer_km=str(odometer)),
    )


def test_grooming_run_lifecycle_and_overlap(zone_member_cli: Cli) -> None:
    seed_cat(zone_member_cli)
    run = zone_member_cli.ok(
        "grooming",
        "run-add",
        "GR-01",
        *flags(zone="T-01", planned_start="2026-01-10T18:00", vehicle="CAT-01", operator="M-01"),
    )
    assert isinstance(run, dict) and run["status"] == "planned"
    zone_member_cli.ok(
        "grooming",
        "run-add",
        "GR-02",
        *flags(zone="T-01", planned_start="2026-01-10T20:00", vehicle="CAT-01"),
    )
    zone_member_cli.ok(
        "grooming", "run-advance", "GR-01", "in_progress", "--at", "2026-01-10T18:05"
    )
    assert (
        zone_member_cli.error(
            "grooming", "run-advance", "GR-02", "in_progress", "--at", "2026-01-10T18:30"
        )
        == "grooming_overlap"
    )
    assert (
        zone_member_cli.validation_error(
            "grooming", "run-advance", "GR-01", "completed", "--at", "2026-01-10T21:00"
        )
        == "pass_count_required"
    )
    done = zone_member_cli.ok(
        "grooming",
        "run-advance",
        "GR-01",
        "completed",
        *flags(at="2026-01-10T21:00", pass_count="3", fuel_litres_tenths="450"),
    )
    assert isinstance(done, dict) and done["pass_count"] == 3
    assert (
        zone_member_cli.error("grooming", "run-advance", "GR-01", "in_progress")
        == "invalid_state_transition"
    )
    code, summary, _ = zone_member_cli.json("grooming", "summary")
    assert code == 1  # the January run is stale against the real clock
    assert isinstance(summary, dict) and summary["completed_passes"] == 3


def test_grooming_rejects_wrong_zone_and_vehicle(cli: Cli) -> None:
    seed_zone(cli, "L-01", kind="lift")
    seed_zone(cli)
    cli.ok("fleet", "vehicle-add", "SM-01", "--name", "Sled", "--kind", "snowmobile")
    assert (
        cli.validation_error(
            "grooming", "run-add", "GR-01", "--zone", "L-01", "--planned-start", "2026-01-10T18:00"
        )
        == "zone_not_groomable"
    )
    assert (
        cli.validation_error(
            "grooming",
            "run-add",
            "GR-01",
            *flags(zone="T-01", planned_start="2026-01-10T18:00", vehicle="SM-01"),
        )
        == "vehicle_not_groomer"
    )
    plan = cli.ok(
        "grooming",
        "plan-set",
        *flags(zone="T-01", weekday="friday", target_time="17:30", priority="1"),
    )
    assert isinstance(plan, dict) and plan["target_time"] == "17:30"
    assert (
        cli.validation_error(
            "grooming", "plan-set", *flags(zone="T-01", weekday="friday", target_time="25:00")
        )
        == "invalid_time"
    )
