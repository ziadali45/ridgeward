"""Service schedules, meter readings, and fuel consumption."""

from __future__ import annotations

from conftest import Cli
from fleet_support import TODAY, answer, err, ok, reading, refusals, seed_schedule, seed_vehicle


def test_schedule_derives_next_due_from_baseline(fleet: Cli) -> None:
    made = seed_schedule(fleet)
    assert (made["last_hours"], made["next_due_hours"]) == (2000, 2250)
    assert (made["remaining_hours"], made["state"]) == (250, "ok")
    assert made["next_due_km"] is None and made["remaining_km"] is None


def test_schedule_state_moves_with_the_meters(fleet: Cli) -> None:
    seed_schedule(fleet)
    reading(fleet, engine_hours="2230")
    soon = ok(fleet, "service-list", state="due_soon")
    assert [(row["code"], row["remaining_hours"]) for row in soon] == [("SVC-OIL", 20)]
    reading(fleet, engine_hours="2250")
    over = ok(fleet, "service-list", state="overdue")
    assert [(row["code"], row["remaining_hours"]) for row in over] == [("SVC-OIL", 0)]
    assert ok(fleet, "service-list", state="ok") == []


def test_schedule_km_interval_trips_on_its_own(fleet: Cli) -> None:
    made = seed_schedule(
        fleet, "SVC-TRACK", kind="track_tension", interval_hours=None, interval_km="1000"
    )
    assert (made["last_km"], made["next_due_km"], made["remaining_km"]) == (12000, 13000, 1000)
    reading(fleet, odometer_km="12600")
    rows = ok(fleet, "service-list", vehicle="CAT-01", kind="track_tension")
    assert (rows[0]["remaining_km"], rows[0]["state"]) == (400, "due_soon")


def test_schedule_refusals(fleet: Cli) -> None:
    seed_schedule(fleet)
    refusals(
        fleet,
        (
            (
                "duplicate_service_schedule",
                "service-add",
                "SVC-OIL-2",
                {"vehicle": "CAT-01", "kind": "engine_oil", "interval_hours": "100"},
            ),
            (
                "service_interval_required",
                "service-add",
                "SVC-X",
                {"vehicle": "CAT-01", "kind": "brakes"},
            ),
            (
                "baseline_ahead",
                "service-add",
                "SVC-Y",
                {
                    "vehicle": "CAT-01",
                    "kind": "brakes",
                    "interval_hours": "100",
                    "last_hours": "2001",
                },
            ),
            (
                "vehicle_not_found",
                "service-add",
                "SVC-Z",
                {"vehicle": "NOPE-01", "kind": "brakes", "interval_hours": "100"},
            ),
        ),
    )


def test_complete_advances_baseline_and_meters(fleet: Cli) -> None:
    from fleet_support import TODAY

    seed_schedule(fleet)
    reading(fleet, engine_hours="2240", odometer_km="12400")
    done = ok(
        fleet, "service-complete", "SVC-OIL", cost_cents="45000", done_on=TODAY, engine_hours="2245"
    )
    assert (done["last_hours"], done["next_due_hours"], done["state"]) == (2245, 2495, "ok")
    assert (done["cost_cents"], done["done_on"]) == (45000, TODAY)
    shown = fleet.ok("fleet", "vehicle-show", "CAT-01")
    assert (shown["odometer_km"], shown["engine_hours"]) == (12400, 2245)


def test_complete_refusals(fleet: Cli) -> None:
    seed_schedule(fleet)
    refusals(
        fleet,
        (
            (
                "odometer_backwards",
                "service-complete",
                "SVC-OIL",
                {"cost_cents": "100", "odometer_km": "11000"},
            ),
            ("service_schedule_not_found", "service-complete", "SVC-NOPE", {"cost_cents": "100"}),
            (
                "date_in_future",
                "service-complete",
                "SVC-OIL",
                {"cost_cents": "100", "done_on": "2999-01-01"},
            ),
        ),
    )


def test_service_due_exits_one_only_when_attention(fleet: Cli) -> None:
    seed_schedule(fleet)
    seed_schedule(fleet, "SVC-HYD", kind="hydraulics", interval_hours="100")
    assert answer(fleet, 0, "service-due") == []
    reading(fleet, engine_hours="2110")
    due = answer(fleet, 1, "service-due")
    assert [(row["code"], row["state"], row["remaining_hours"]) for row in due] == [
        ("SVC-HYD", "overdue", -10)
    ]
    reading(fleet, engine_hours="2230")
    due = answer(fleet, 1, "service-due", vehicle="CAT-01")
    assert [row["code"] for row in due] == ["SVC-HYD", "SVC-OIL"]
    assert answer(fleet, 0, "service-due", vehicle="SM-01") == []


def test_reading_moves_both_meters_exactly(fleet: Cli) -> None:
    moved = reading(fleet, odometer_km="12150", engine_hours="2012")
    assert (moved["odometer_km"], moved["engine_hours"]) == (12150, 2012)
    shown = fleet.ok("fleet", "vehicle-show", "CAT-01")
    assert (shown["odometer_km"], shown["engine_hours"]) == (12150, 2012)


def test_reading_moves_one_meter_and_keeps_the_other(fleet: Cli) -> None:
    moved = reading(fleet, "SM-01", engine_hours="415")
    assert (moved["odometer_km"], moved["engine_hours"]) == (3000, 415)


def test_reading_refuses_backwards_meters(fleet: Cli) -> None:
    refusals(
        fleet,
        (
            ("odometer_backwards", "vehicle-reading", "CAT-01", {"odometer_km": "11999"}),
            ("engine_hours_backwards", "vehicle-reading", "CAT-01", {"engine_hours": "1999"}),
        ),
    )
    shown = fleet.ok("fleet", "vehicle-show", "CAT-01")
    assert (shown["odometer_km"], shown["engine_hours"]) == (12000, 2000)


def test_reading_refuses_no_movement_and_no_meter(fleet: Cli) -> None:
    refusals(
        fleet,
        (
            (
                "no_changes",
                "vehicle-reading",
                "CAT-01",
                {"odometer_km": "12000", "engine_hours": "2000"},
            ),
            ("reading_required", "vehicle-reading", "CAT-01", {}),
        ),
    )


def test_reading_refuses_retired_and_unknown_vehicles(fleet: Cli) -> None:
    seed_vehicle(fleet, "OLD-01", name="Old Cat")
    fleet.ok("fleet", "vehicle-status", "OLD-01", "retired")
    err(fleet, "vehicle_retired", "vehicle-reading", "OLD-01", engine_hours="2001")
    err(fleet, "vehicle_not_found", "vehicle-reading", "NOPE-01", engine_hours="1")


def _fill(fleet: Cli, litres: str, km: str, hours: str, cost: str) -> object:
    return ok(
        fleet,
        "fuel-log",
        vehicle="CAT-01",
        litres_tenths=litres,
        odometer_km=km,
        engine_hours=hours,
        cost_cents=cost,
        at=f"{TODAY}T08:00",
    )


def test_fuel_log_records_engine_hours(fleet: Cli) -> None:
    entry = _fill(fleet, "800", "12000", "2000", "14400")
    assert (entry["litres_tenths"], entry["engine_hours"], entry["cost_cents"]) == (
        800,
        2000,
        14400,
    )
    refusals(
        fleet,
        (
            (
                "engine_hours_backwards",
                "fuel-log",
                None,
                {
                    "vehicle": "CAT-01",
                    "litres_tenths": "100",
                    "odometer_km": "12100",
                    "engine_hours": "1999",
                    "cost_cents": "1800",
                },
            )
        ),
    )


def test_consumption_per_hour_and_per_100km(fleet: Cli) -> None:
    _fill(fleet, "800", "12000", "2000", "14400")
    _fill(fleet, "600", "12300", "2020", "10800")
    _fill(fleet, "400", "12500", "2030", "7200")
    report = ok(fleet, "fuel-report", vehicle="CAT-01")
    row = report["vehicles"][0]
    # Burned after first fill: 100.0 litres over 30 hours, 500 km.
    assert (row["fills"], row["litres_tenths"], row["cost_cents"]) == (3, 1800, 32400)
    assert (row["distance_km"], row["engine_hours_span"]) == (500, 30)
    assert row["litres_per_hour_x100"] == 333  # 3.33 L/h
    assert row["litres_per_100km_x100"] == 2000  # 20.00 L/100km
    assert (report["total_litres_tenths"], report["total_cost_cents"]) == (1800, 32400)


def test_fuel_report_window_and_empty(fleet: Cli) -> None:
    _fill(fleet, "800", "12000", "2000", "14400")
    empty = ok(fleet, "fuel-report", vehicle="SM-01")
    assert empty["vehicles"] == [] and empty["total_cost_cents"] == 0
    single = ok(fleet, "fuel-report", from_on=TODAY, to_on=TODAY)
    assert single["vehicles"][0]["litres_per_hour_x100"] is None
    refusals(
        fleet,
        (
            (
                "window_backwards",
                "fuel-report",
                None,
                {"from_on": "2026-02-01", "to_on": "2026-01-01"},
            )
        ),
    )
