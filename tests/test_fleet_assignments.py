"""Fleet assignments, service due dates, work orders, and cost windows."""

from conftest import Cli
from fleet_support import (
    TODAY,
    YESTERDAY,
    answer,
    assign_error,
    day_offset,
    err,
    ok,
    reading,
    record_items,
    seed_inspection,
    seed_licence,
    seed_schedule,
    seed_vehicle,
    seed_work,
)


def test_assignment_happy_path_and_handover(fleet: Cli) -> None:
    from fleet_support import seed_assignment, seed_licence

    seed_licence(fleet)
    made = seed_assignment(fleet)
    assert (made["duration_minutes"], made["status"]) == (480, "assigned")
    assign_error(
        fleet, "operator_overlap", "ASN-02", starts_at=f"{TODAY}T13:00", ends_at=f"{TODAY}T15:00"
    )
    handover = seed_assignment(
        fleet, "ASN-03", starts_at=f"{TODAY}T14:00", ends_at=f"{TODAY}T18:00"
    )
    assert handover["duration_minutes"] == 240
    rows = ok(fleet, "operator-list", on=TODAY)
    assert [row["code"] for row in rows] == ["ASN-01", "ASN-03"]


def test_assignment_requires_licence_and_service(fleet: Cli) -> None:
    from fleet_support import seed_licence

    assign_error(fleet, "operator_not_licensed")
    seed_licence(fleet, "LIC-OLD", issued_on="2020-01-01", expires_on="2021-01-01")
    assign_error(fleet, "operator_not_licensed")
    seed_licence(fleet)
    fleet.ok("fleet", "vehicle-status", "CAT-01", "maintenance")
    assign_error(fleet, "vehicle_not_in_service")
    assign_error(
        fleet,
        "assignment_window_backwards",
        "ASN-09",
        vehicle="SM-01",
        starts_at=f"{TODAY}T14:00",
        ends_at=f"{TODAY}T06:00",
    )


def test_service_due_soon_boundaries_are_exact(fleet: Cli) -> None:
    seed_schedule(fleet, interval_hours="100", interval_km="2000")
    reading(fleet, engine_hours="2074", odometer_km="13499")
    rows = ok(fleet, "service-list", vehicle="CAT-01")
    assert rows[0]["remaining_hours"] == 26 and rows[0]["state"] == "ok"
    reading(fleet, engine_hours="2075")
    rows = ok(fleet, "service-list", vehicle="CAT-01")
    assert rows[0]["remaining_hours"] == 25 and rows[0]["state"] == "due_soon"
    ok(fleet, "service-complete", "SVC-OIL", cost_cents="1", done_on=YESTERDAY)
    rows = ok(fleet, "service-list", vehicle="CAT-01")
    assert rows[0]["last_on"] == YESTERDAY and rows[0]["next_due_km"] == 15499


def test_work_order_money_at_the_edges(fleet: Cli) -> None:
    seed_work(fleet, opened_on=TODAY)
    free = ok(fleet, "work-part-add", "WO-01", name="Warranty seal", quantity="1", unit_cents="0")
    assert free["parts_cents"] == 0 and free["part_lines"] == 1
    half = ok(
        fleet,
        "work-labour-add",
        "WO-01",
        minutes="1",
        rate_cents_per_hour="30",
        mechanic="Night mechanic",
        worked_on=TODAY,
    )
    assert half["line_total_cents"] == 1  # half a cent rounds up
    closed = ok(fleet, "work-close", "WO-01", resolution="Seal under warranty")
    assert closed["total_cents"] == 1 and closed["labour_minutes"] == 1


def test_inspection_yesterday_still_earns_service(fleet: Cli) -> None:
    fleet.ok("fleet", "vehicle-status", "CAT-01", "maintenance")
    seed_inspection(fleet, inspected_on=YESTERDAY)
    record_items(fleet, radio="na", blade_or_groomer="fail:minor")
    done = ok(fleet, "inspection-complete", "INSP-01")
    assert done["result"] == "fail" and done["gate"]["reason"] == "inspection_failed"
    seed_inspection(fleet, "INSP-02", inspected_on=YESTERDAY)
    record_items(fleet, "INSP-02")
    ok(fleet, "inspection-complete", "INSP-02")
    back = fleet.ok("fleet", "vehicle-status", "CAT-01", "in_service")
    assert back["status"] == "in_service"
    err(fleet, "inspection_not_open", "inspection-complete", "INSP-02")
    err(
        fleet, "inspection_not_open", "inspection-item-add", "INSP-02", item="lights", result="pass"
    )


def test_assignment_window_and_licence_edges(fleet: Cli) -> None:
    seed_licence(fleet, expires_on=TODAY)
    made = ok(
        fleet,
        "operator-assign",
        "ASN-EDGE",
        vehicle="CAT-01",
        member="M-01",
        starts_at=f"{TODAY}T00:00",
        ends_at=f"{day_offset(1)}T00:00",
    )
    assert made["duration_minutes"] == 1440
    assign_error(
        fleet,
        "operator_not_licensed",
        "ASN-LATE",
        starts_at=f"{day_offset(1)}T06:00",
        ends_at=f"{day_offset(1)}T07:00",
    )
    seed_vehicle(
        fleet, "TRK-01", name="Yard Truck", kind="truck", odometer_km="80000", engine_hours="9000"
    )
    assign_error(
        fleet,
        "operator_not_licensed",
        "ASN-TRK",
        vehicle="TRK-01",
        starts_at=f"{day_offset(2)}T06:00",
        ends_at=f"{day_offset(2)}T07:00",
    )


def test_cost_and_fuel_windows_exclude_outside_days(fleet: Cli) -> None:
    seed_schedule(fleet)
    ok(fleet, "service-complete", "SVC-OIL", cost_cents="777", done_on=YESTERDAY)
    inside = ok(fleet, "cost-report", vehicle="CAT-01", from_on=YESTERDAY, to_on=YESTERDAY)
    assert inside["settled_cents"] == 777
    outside = ok(fleet, "cost-report", vehicle="CAT-01", from_on=TODAY, to_on=TODAY)
    assert outside["settled_cents"] == 0
    ok(
        fleet,
        "fuel-log",
        vehicle="SM-01",
        litres_tenths="250",
        odometer_km="3000",
        engine_hours="400",
        cost_cents="4500",
        at=f"{YESTERDAY}T07:30",
    )
    report = ok(fleet, "fuel-report", vehicle="SM-01", from_on=TODAY)
    assert report["vehicles"] == [] and report["total_litres_tenths"] == 0
    report = ok(fleet, "fuel-report", vehicle="SM-01", to_on=YESTERDAY)
    assert report["total_cost_cents"] == 4500


def test_workshop_registers_answer_filtered_views(fleet: Cli) -> None:
    seed_schedule(fleet, interval_km="5000")
    seed_schedule(fleet, "SVC-SLED", vehicle="SM-01", kind="brakes", interval_hours="50")
    seed_work(fleet, "WO-YARD", vehicle="SM-01", fault="Starter motor intermittent")
    seed_licence(fleet)
    seed_inspection(fleet)
    assert [r["code"] for r in ok(fleet, "service-list", vehicle="SM-01")] == ["SVC-SLED"]
    assert [r["code"] for r in ok(fleet, "service-list", kind="engine_oil")] == ["SVC-OIL"]
    assert ok(fleet, "service-list", state="overdue") == []
    assert [r["code"] for r in ok(fleet, "work-list", priority="high")] == ["WO-YARD"]
    assert ok(fleet, "work-list", status="closed") == []
    assert [r["code"] for r in ok(fleet, "licence-list", vehicle_kind="snowcat")] == ["LIC-01"]
    assert ok(fleet, "licence-list", vehicle_kind="truck") == []
    assert [r["code"] for r in ok(fleet, "inspection-list", status="open")] == ["INSP-01"]
    assert ok(fleet, "inspection-list", result="fail") == []
    assert ok(fleet, "operator-list", member="M-01") == []
    assert ok(fleet, "wear-list", component="belt") == []
    due = answer(fleet, 0, "service-due", vehicle="SM-01")
    assert due == []
    sled_cost = ok(fleet, "cost-report", vehicle="SM-01")
    assert sled_cost["vehicles"][0]["vehicle_code"] == "SM-01"
    assert sled_cost["vehicles"][0]["settled_cents"] == 0
    assert sled_cost["open_committed_cents"] == 0
    cat_fuel = ok(fleet, "fuel-report", vehicle="CAT-01")
    assert cat_fuel["vehicles"] == [] and cat_fuel["from_on"] is None
    shown = ok(fleet, "work-show", "WO-YARD")
    assert shown["vehicle_code"] == "SM-01" and shown["fault"].startswith("Starter")
    assert shown["priority"] == "high" and shown["status"] == "open"
    assert shown["closed_on"] is None and shown["resolution"] == ""
    assert shown["none_parts"] is False and shown["none_labour"] is False
    assert shown["labour_minutes"] == 0 and shown["parts_cents"] == 0
    schedule = ok(fleet, "service-list", vehicle="CAT-01")[0]
    assert schedule["next_due_km"] == 17000 and schedule["remaining_km"] == 5000
    assert schedule["interval_hours"] == 250 and schedule["last_km"] == 12000
    assert schedule["status"] == "active" and schedule["notes"] == ""
    licence = ok(fleet, "licence-list", member="M-01")[0]
    assert licence["licence_number"] == "CAT-2025-001"
    assert licence["issued_on"] == "2025-01-01" and licence["expires_on"] == "2027-12-31"
    inspection = ok(fleet, "inspection-list", vehicle="CAT-01")[0]
    assert inspection["inspector_code"] == "M-01" and inspection["items_recorded"] == 0
    assert inspection["critical_defects"] == 0 and inspection["result"] is None
    yard = fleet.ok("fleet", "vehicle-show", "SM-01")
    assert yard["kind"] == "snowmobile" and yard["name"] == "Patrol Sled"
    assert yard["odometer_km"] == 3000 and yard["engine_hours"] == 400
    assert yard["status"] == "in_service" and yard["acquired_on"] is None
    cat = fleet.ok("fleet", "vehicle-show", "CAT-01")
    assert cat["kind"] == "snowcat" and cat["name"] == "Big Cat"
    assert cat["odometer_km"] == 12000 and cat["engine_hours"] == 2000
