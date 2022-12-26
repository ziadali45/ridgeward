"""Daily inspections, the in-service gate, and fleet reports."""

from __future__ import annotations

from conftest import Cli
from fleet_support import (
    TODAY,
    answer,
    err,
    labour,
    ok,
    reading,
    record_items,
    refusals,
    seed_inspection,
    seed_schedule,
    seed_work,
)


def test_inspection_opens_at_register_meters(fleet: Cli) -> None:
    made = seed_inspection(fleet)
    assert (made["status"], made["result"], made["items_recorded"]) == ("open", None, 0)
    assert (made["odometer_km"], made["engine_hours"]) == (12000, 2000)
    assert made["inspector_code"] == "M-01" and made["inspected_on"] == TODAY


def test_items_record_once_with_honest_severity(fleet: Cli) -> None:
    seed_inspection(fleet)
    first = ok(fleet, "inspection-item-add", "INSP-01", item="lights", result="pass")
    assert (first["items_recorded"], first["items_remaining"]) == (1, 9)
    refusals(
        fleet,
        (
            (
                "duplicate_inspection_item",
                "inspection-item-add",
                "INSP-01",
                {"item": "lights", "result": "pass"},
            ),
            (
                "severity_required",
                "inspection-item-add",
                "INSP-01",
                {"item": "brakes", "result": "fail"},
            ),
            (
                "severity_not_allowed",
                "inspection-item-add",
                "INSP-01",
                {"item": "brakes", "result": "pass", "severity": "minor"},
            ),
        ),
    )
    failed = ok(
        fleet, "inspection-item-add", "INSP-01", item="brakes", result="fail", severity="major"
    )
    assert (failed["items_failed"], failed["critical_defects"]) == (1, 0)


def test_inspection_refusals(fleet: Cli) -> None:
    refusals(
        fleet,
        (
            (
                "member_not_found",
                "inspection-add",
                "INSP-X",
                {"vehicle": "CAT-01", "inspector": "NOPE-01", "inspected_on": TODAY},
            ),
            (
                "inspection_not_found",
                "inspection-item-add",
                "INSP-NOPE",
                {"item": "lights", "result": "pass"},
            ),
        ),
    )


def test_complete_requires_every_item(fleet: Cli) -> None:
    seed_inspection(fleet)
    ok(fleet, "inspection-item-add", "INSP-01", item="lights", result="pass")
    err(fleet, "inspection_incomplete", "inspection-complete", "INSP-01")


def test_passing_inspection_earns_return_to_service(fleet: Cli) -> None:
    fleet.ok("fleet", "vehicle-status", "CAT-01", "maintenance")
    assert fleet.error("fleet", "vehicle-status", "CAT-01", "in_service") == "vehicle_no_inspection"
    seed_inspection(fleet)
    record_items(fleet)
    done = ok(fleet, "inspection-complete", "INSP-01")
    assert (done["result"], done["gate"]["eligible"]) == ("pass", True)
    back = fleet.ok("fleet", "vehicle-status", "CAT-01", "in_service")
    assert back["status"] == "in_service"
    rows = ok(fleet, "inspection-list", vehicle="CAT-01", result="pass")
    assert [row["code"] for row in rows] == ["INSP-01"]


def test_critical_defect_pulls_vehicle_out_of_service(fleet: Cli) -> None:
    seed_inspection(fleet)
    record_items(fleet, brakes="fail:critical")
    done = ok(fleet, "inspection-complete", "INSP-01")
    assert (done["result"], done["critical_defects"]) == ("fail", 1)
    assert done["vehicle_status"] == "out_of_service"
    assert done["gate"]["reason"] == "critical_defect"
    assert (
        fleet.error("fleet", "vehicle-status", "CAT-01", "in_service") == "vehicle_critical_defect"
    )


def test_stale_inspection_does_not_earn_service(fleet: Cli) -> None:
    from fleet_support import day_offset

    fleet.ok("fleet", "vehicle-status", "SM-01", "maintenance")
    seed_inspection(fleet, "INSP-OLD", vehicle="SM-01", inspected_on=day_offset(-3))
    record_items(fleet, "INSP-OLD")
    done = ok(fleet, "inspection-complete", "INSP-OLD")
    assert (done["result"], done["gate"]["reason"]) == ("pass", "inspection_stale")
    assert (
        fleet.error("fleet", "vehicle-status", "SM-01", "in_service") == "vehicle_inspection_stale"
    )


def _pass_inspection(fleet: Cli, code: str, vehicle: str) -> None:
    seed_inspection(fleet, code, vehicle=vehicle)
    record_items(fleet, code)
    ok(fleet, "inspection-complete", code)


def test_availability_names_every_hold(fleet: Cli) -> None:
    report = answer(fleet, 1, "availability")
    assert (report["available_count"], report["held_count"]) == (0, 2)
    cat = report["vehicles"][0]
    assert cat["vehicle_code"] == "CAT-01"
    assert cat["holds"] == ["inspection_no_inspection"]
    _pass_inspection(fleet, "INSP-CAT", "CAT-01")
    _pass_inspection(fleet, "INSP-SM", "SM-01")
    clear = answer(fleet, 0, "availability")
    assert (clear["available_count"], clear["attention"]) == (2, False)


def test_availability_flags_overdue_service_and_critical_work(fleet: Cli) -> None:
    _pass_inspection(fleet, "INSP-CAT", "CAT-01")
    _pass_inspection(fleet, "INSP-SM", "SM-01")
    seed_schedule(fleet, interval_hours="100")
    seed_work(fleet, "WO-CRIT", priority="critical", fault="Track pin cracked")
    reading(fleet, engine_hours="2100")
    report = answer(fleet, 1, "availability", kind="snowcat")
    cat = report["vehicles"][0]
    assert cat["holds"] == ["service_overdue", "critical_work_open"]
    assert cat["overdue_services"] == ["SVC-OIL"]
    assert cat["critical_work_orders"] == ["WO-CRIT"]


def test_cost_report_settles_exactly(fleet: Cli) -> None:
    from fleet_support import TODAY

    seed_schedule(fleet)
    ok(fleet, "service-complete", "SVC-OIL", cost_cents="45000", done_on=TODAY)
    seed_work(fleet, opened_on=TODAY)
    ok(fleet, "work-part-add", "WO-01", name="Hose", quantity="2", unit_cents="18750")
    labour(fleet)
    open_report = ok(fleet, "cost-report", vehicle="CAT-01")
    assert open_report["vehicles"][0]["open_committed_cents"] == 55500
    assert open_report["settled_cents"] == 45000
    ok(fleet, "work-close", "WO-01", resolution="Hose replaced", closed_on=TODAY)
    ok(
        fleet,
        "fuel-log",
        vehicle="CAT-01",
        litres_tenths="800",
        odometer_km="12000",
        engine_hours="2000",
        cost_cents="14400",
        at=f"{TODAY}T08:00",
    )
    report = ok(fleet, "cost-report", vehicle="CAT-01", from_on=TODAY, to_on=TODAY)
    row = report["vehicles"][0]
    assert (row["service_cents"], row["parts_cents"], row["labour_cents"]) == (45000, 37500, 18000)
    assert (row["fuel_cents"], row["settled_cents"], row["open_committed_cents"]) == (
        14400,
        114900,
        0,
    )
    assert report["settled_cents"] == 114900
