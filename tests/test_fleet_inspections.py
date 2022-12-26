"""Daily inspections: items, severities, earned in-service gate."""

from __future__ import annotations

from conftest import Cli
from fleet_support import (
    TODAY,
    leaf_error,
    leaf_ok,
    record_items,
    seed_fleet_base,
    seed_inspection,
)


def test_inspection_opens_at_register_meters(cli: Cli) -> None:
    seed_fleet_base(cli)
    made = seed_inspection(cli)
    assert (made["status"], made["result"], made["items_recorded"]) == ("open", None, 0)
    assert (made["odometer_km"], made["engine_hours"]) == (12000, 2000)
    assert made["inspector_code"] == "M-01" and made["inspected_on"] == TODAY


def test_items_record_once_with_honest_severity(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_inspection(cli)
    first = leaf_ok(cli, "inspection-item-add", "INSP-01", item="lights", result="pass")
    assert (first["items_recorded"], first["items_remaining"]) == (1, 9)
    leaf_error(
        cli,
        "duplicate_inspection_item",
        "inspection-item-add",
        "INSP-01",
        item="lights",
        result="pass",
    )
    leaf_error(
        cli,
        "severity_required",
        "inspection-item-add",
        "INSP-01",
        exit_code=2,
        item="brakes",
        result="fail",
    )
    leaf_error(
        cli,
        "severity_not_allowed",
        "inspection-item-add",
        "INSP-01",
        exit_code=2,
        item="brakes",
        result="pass",
        severity="minor",
    )
    failed = leaf_ok(
        cli, "inspection-item-add", "INSP-01", item="brakes", result="fail", severity="major"
    )
    assert (failed["items_failed"], failed["critical_defects"]) == (1, 0)


def test_inspection_refusals(cli: Cli) -> None:
    seed_fleet_base(cli)
    leaf_error(
        cli,
        "member_not_found",
        "inspection-add",
        "INSP-X",
        vehicle="CAT-01",
        inspector="NOPE-01",
        inspected_on=TODAY,
    )
    leaf_error(
        cli,
        "inspection_not_found",
        "inspection-item-add",
        "INSP-NOPE",
        item="lights",
        result="pass",
    )


def test_complete_requires_every_item(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_inspection(cli)
    leaf_ok(cli, "inspection-item-add", "INSP-01", item="lights", result="pass")
    leaf_error(cli, "inspection_incomplete", "inspection-complete", "INSP-01")


def test_passing_inspection_earns_return_to_service(cli: Cli) -> None:
    seed_fleet_base(cli)
    cli.ok("fleet", "vehicle-status", "CAT-01", "maintenance")
    assert cli.error("fleet", "vehicle-status", "CAT-01", "in_service") == "vehicle_no_inspection"
    seed_inspection(cli)
    record_items(cli)
    done = leaf_ok(cli, "inspection-complete", "INSP-01")
    assert (done["result"], done["gate"]["eligible"]) == ("pass", True)
    back = cli.ok("fleet", "vehicle-status", "CAT-01", "in_service")
    assert back["status"] == "in_service"
    rows = leaf_ok(cli, "inspection-list", vehicle="CAT-01", result="pass")
    assert [row["code"] for row in rows] == ["INSP-01"]


def test_critical_defect_pulls_vehicle_out_of_service(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_inspection(cli)
    record_items(cli, brakes="fail:critical")
    done = leaf_ok(cli, "inspection-complete", "INSP-01")
    assert (done["result"], done["critical_defects"]) == ("fail", 1)
    assert done["vehicle_status"] == "out_of_service"
    assert done["gate"]["reason"] == "critical_defect"
    assert cli.error("fleet", "vehicle-status", "CAT-01", "in_service") == "vehicle_critical_defect"


def test_stale_inspection_does_not_earn_service(cli: Cli) -> None:
    from fleet_support import day_offset

    seed_fleet_base(cli)
    cli.ok("fleet", "vehicle-status", "SM-01", "maintenance")
    seed_inspection(cli, "INSP-OLD", vehicle="SM-01", inspected_on=day_offset(-3))
    record_items(cli, "INSP-OLD")
    done = leaf_ok(cli, "inspection-complete", "INSP-OLD")
    assert (done["result"], done["gate"]["reason"]) == ("pass", "inspection_stale")
    assert cli.error("fleet", "vehicle-status", "SM-01", "in_service") == "vehicle_inspection_stale"
