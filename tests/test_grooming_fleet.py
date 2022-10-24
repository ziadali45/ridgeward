"""Grooming runs and fleet maintenance rules."""

from __future__ import annotations

from conftest import Cli, answer, flags, seed_zone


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
        zone_member_cli.error(
            "grooming", "run-advance", "GR-01", "completed", "--at", "2026-01-10T21:00", exit_code=2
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
            *flags(zone="T-01", planned_start="2026-01-10T18:00", vehicle="SM-01"),
            exit_code=2,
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
        cli.error(
            "grooming",
            "plan-set",
            *flags(zone="T-01", weekday="friday", target_time="25:00"),
            exit_code=2,
        )
        == "invalid_time"
    )


def test_maintenance_due_and_completion(cli: Cli) -> None:
    seed_cat(cli)
    assert (
        cli.error(
            "fleet", "maintenance-schedule", "--vehicle", "CAT-01", "--kind", "service", exit_code=2
        )
        == "maintenance_due_required"
    )
    record = cli.ok(
        "fleet",
        "maintenance-schedule",
        *flags(vehicle="CAT-01", kind="safety_check", due_odometer_km="12000"),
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
        *flags(
            vehicle="CAT-01",
            litres_tenths="800",
            odometer_km="12100",
            cost_cents="9600",
            at="2026-01-10T07:00",
        ),
    )
    assert isinstance(entry, dict) and entry["litres_tenths"] == 800
    assert (
        cli.error(
            "fleet",
            "fuel-log",
            *flags(vehicle="CAT-01", litres_tenths="100", odometer_km="12000", cost_cents="1200"),
            exit_code=2,
        )
        == "odometer_backwards"
    )
    cli.ok("fleet", "vehicle-status", "CAT-01", "retired")
    assert cli.error("fleet", "vehicle-status", "CAT-01", "in_service") == "vehicle_retired"
    summary = cli.ok("fleet", "summary")
    assert isinstance(summary, dict) and summary["fuel_cost_cents"] == 9600


def _vehicle(cli: Cli, code: str = "V-01", **overrides: str) -> object:
    values = {"name": f"Vehicle {code}", "kind": "snowcat", "odometer_km": "12000"}
    values.update(overrides)
    return cli.ok("fleet", "vehicle-add", code, *flags(**values))


def _maintenance(cli: Cli, vehicle: str = "V-01", **overrides: str) -> dict[str, object]:
    values = {"vehicle": vehicle, "kind": "service", "due_on": "2026-02-01"}
    values.update(overrides)
    payload = cli.ok("fleet", "maintenance-schedule", *flags(**values))
    assert isinstance(payload, dict)
    return payload


def _fuel(cli: Cli, vehicle: str = "V-01", **overrides: str) -> object:
    values = {
        "vehicle": vehicle,
        "litres_tenths": "450",
        "odometer_km": "12100",
        "cost_cents": "7200",
        "at": "2026-01-10T08:00:00",
    }
    values.update(overrides)
    return cli.ok("fleet", "fuel-log", *flags(**values))


def _fuel_refusal(cli: Cli, exit_code: int = 2, **overrides: str) -> str:
    values = {
        "vehicle": "V-01",
        "litres_tenths": "100",
        "odometer_km": "12100",
        "cost_cents": "900",
        "at": "2026-01-10T08:00:00",
    }
    values.update(overrides)
    return cli.error("fleet", "fuel-log", *flags(**values), exit_code=exit_code)


def test_retired_vehicle_refuses_everything(cli: Cli) -> None:
    _vehicle(cli)
    retired = cli.ok("fleet", "vehicle-status", "V-01", "retired")
    assert retired["status"] == "retired"
    assert cli.error("fleet", "vehicle-status", "V-01", "in_service") == "vehicle_retired"
    assert cli.error("fleet", "vehicle-status", "V-01", "maintenance") == "vehicle_retired"
    assert cli.error("fleet", "vehicle-status", "V-01", "retired", exit_code=2) == "no_changes"
    schedule = cli.error(
        "fleet",
        "maintenance-schedule",
        *flags(vehicle="V-01", kind="repair", due_on="2026-03-01"),
    )
    assert schedule == "vehicle_retired"
    assert _fuel_refusal(cli, exit_code=1) == "vehicle_retired"
    shown = cli.ok("fleet", "vehicle-show", "V-01")
    assert shown["odometer_km"] == 12000
    assert cli.ok("fleet", "maintenance-list", "--vehicle", "V-01") == []


def test_vehicle_status_and_list_filters(cli: Cli) -> None:
    _vehicle(cli, "V-01")
    _vehicle(cli, "V-02", kind="truck", odometer_km="80000")
    _vehicle(cli, "V-03", kind="snowmobile", odometer_km="3000")
    assert cli.error("fleet", "vehicle-status", "V-01", "in_service", exit_code=2) == "no_changes"
    cli.ok("fleet", "vehicle-status", "V-02", "maintenance")
    cli.ok("fleet", "vehicle-status", "V-03", "out_of_service")
    in_service = cli.ok("fleet", "vehicle-list", "--status", "in_service")
    assert [row["code"] for row in in_service] == ["V-01"]
    trucks = cli.ok("fleet", "vehicle-list", "--kind", "truck")
    assert [row["code"] for row in trucks] == ["V-02"]
    assert trucks[0]["status"] == "maintenance"
    both = cli.ok("fleet", "vehicle-list", "--status", "maintenance", "--kind", "snowcat")
    assert both == []
    assert cli.error("fleet", "vehicle-show", "V-99") == "vehicle_not_found"


def test_maintenance_schedule_validation(cli: Cli) -> None:
    _vehicle(cli)
    no_due = cli.error(
        "fleet", "maintenance-schedule", *flags(vehicle="V-01", kind="service"), exit_code=2
    )
    assert no_due == "maintenance_due_required"
    behind = cli.error(
        "fleet",
        "maintenance-schedule",
        *flags(vehicle="V-01", kind="track", due_odometer_km="11999"),
        exit_code=2,
    )
    assert behind == "due_odometer_behind"
    at_current = _maintenance(cli, kind="track", due_on=None, due_odometer_km="12000")
    assert at_current["due_odometer_km"] == 12000
    assert at_current["due_on"] is None
    assert at_current["status"] == "scheduled"
    ghost = cli.error(
        "fleet",
        "maintenance-schedule",
        *flags(vehicle="V-99", kind="service", due_on="2026-02-01"),
    )
    assert ghost == "vehicle_not_found"


def test_maintenance_list_filters_and_due_flags(cli: Cli) -> None:
    _vehicle(cli, "V-01")
    _vehicle(cli, "V-02", kind="truck", odometer_km="50000")
    overdue_by_date = _maintenance(cli, due_on="2020-01-01")
    _maintenance(cli, "V-02", kind="inspection", due_on="2999-01-01")
    by_odometer = _maintenance(cli, kind="hydraulics", due_on=None, due_odometer_km="12000")
    mine = cli.ok("fleet", "maintenance-list", "--vehicle", "V-01")
    assert [row["id"] for row in mine] == [overdue_by_date["id"], by_odometer["id"]]
    scheduled = cli.ok("fleet", "maintenance-list", "--status", "scheduled")
    assert len(scheduled) == 3
    assert cli.ok("fleet", "maintenance-list", "--status", "completed") == []
    due = answer(cli, 1, "fleet", "maintenance-due", "--within-days", "0")
    assert [row["id"] for row in due] == [overdue_by_date["id"], by_odometer["id"]]
    assert due[0]["overdue"] is True
    assert due[0]["vehicle_code"] == "V-01"
    assert due[1]["overdue"] is True
    assert due[1]["kind"] == "hydraulics"


def test_complete_maintenance_paths(cli: Cli) -> None:
    _vehicle(cli)
    record = _maintenance(cli)
    missing = cli.error("fleet", "maintenance-complete", "999", "--cost-cents", "1000")
    assert missing == "maintenance_not_found"
    future = cli.error(
        "fleet",
        "maintenance-complete",
        str(record["id"]),
        *flags(cost_cents="1000", completed_on="2999-01-01"),
        exit_code=2,
    )
    assert future == "date_in_future"
    backwards = cli.error(
        "fleet",
        "maintenance-complete",
        str(record["id"]),
        *flags(cost_cents="1000", completed_on="2026-01-20", odometer_km="11900"),
        exit_code=2,
    )
    assert backwards == "odometer_backwards"
    # Completing without an odometer leaves the vehicle reading untouched.
    done = cli.ok(
        "fleet",
        "maintenance-complete",
        str(record["id"]),
        *flags(cost_cents="45000", completed_on="2026-01-20"),
    )
    assert done["status"] == "completed"
    assert done["completed_on"] == "2026-01-20"
    assert done["cost_cents"] == 45000
    assert cli.ok("fleet", "vehicle-show", "V-01")["odometer_km"] == 12000
    again = cli.error("fleet", "maintenance-complete", str(record["id"]), "--cost-cents", "1")
    assert again == "maintenance_not_scheduled"
    second = _maintenance(cli, kind="safety_check", due_on="2026-03-01")
    cli.ok(
        "fleet",
        "maintenance-complete",
        str(second["id"]),
        *flags(cost_cents="5000", completed_on="2026-02-15", odometer_km="12500"),
    )
    assert cli.ok("fleet", "vehicle-show", "V-01")["odometer_km"] == 12500


def test_fuel_log_validation_and_summary(cli: Cli) -> None:
    _vehicle(cli)
    assert _fuel_refusal(cli, odometer_km="11999") == "odometer_backwards"
    assert _fuel_refusal(cli, at="2999-01-10T08:00:00") == "date_in_future"
    logged = _fuel(cli)
    assert logged["vehicle_code"] == "V-01"
    assert logged["litres_tenths"] == 450
    assert logged["cost_cents"] == 7200
    assert logged["odometer_km"] == 12100
    _fuel(
        cli, litres_tenths="300", odometer_km="12300", cost_cents="4800", at="2026-01-12T08:00:00"
    )
    summary = cli.ok("fleet", "summary")
    assert summary["fuel_litres_tenths"] == 750
    assert summary["fuel_cost_cents"] == 12000
    assert summary["vehicles_by_status"] == {"in_service": 1}
    assert summary["maintenance_spend_cents"] == 0
