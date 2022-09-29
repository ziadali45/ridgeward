"""Shuttle routes, stops, schedules, runs, and lot incidents."""

from __future__ import annotations

from conftest import Cli, flags, seed_member
from parking_support import (
    DAY,
    finish_early_run,
    finish_run,
    parking_error,
    parking_ok,
    seed_entry,
    seed_incident,
    seed_route,
    seed_run,
    seed_schedule,
    seed_stop,
)


def test_stops_sequence_and_offsets_must_rise(parking: Cli) -> None:
    seed_route(parking)
    seed_stop(parking, name="Base Lodge", sequence="1", minute_offset="0")
    seed_stop(parking, "STP-02", name="Lot A", sequence="2", minute_offset="12", lot="LOT-A")
    seed_stop(parking, "STP-03", name="Village", sequence="3", minute_offset="25")
    stops = parking_ok(parking, "stop-list", "--route", "RT-01")
    assert [stop["code"] for stop in stops] == ["STP-01", "STP-02", "STP-03"]
    assert stops[1]["lot_code"] == "LOT-A"
    parking_error(
        parking,
        "duplicate_stop_sequence",
        "stop-add",
        "STP-04",
        *flags(route="RT-01", name="Again", sequence="2", minute_offset="15"),
    )
    # A stop between 2 and 3 cannot carry an offset past stop 3.
    parking_error(
        parking,
        "stop_offset_out_of_order",
        "stop-add",
        "STP-04",
        *flags(route="RT-01", name="Early", sequence="4", minute_offset="20"),
    )
    route = parking_ok(parking, "route-list")[0]
    assert route["stops_count"] == 3
    assert route["status"] == "active"


def test_schedule_headway_departures_and_overlap(parking: Cli) -> None:
    seed_route(parking)
    schedule = seed_schedule(parking)
    # 450..1050 every 30 minutes: 21 departures, last at 1050.
    assert schedule["departures"] == 21
    assert schedule["last_departure_minute"] == 1050
    assert schedule["window_minutes"] == 600
    # A daily window governs weekdays too, so a weekday overlap is
    # refused even though the day kinds differ.
    parking_error(
        parking,
        "schedule_overlap",
        "schedule-add",
        "SCH-02",
        *flags(
            route="RT-01",
            day_kind="weekday",
            first_minute="600",
            last_minute="900",
            headway_minutes="20",
        ),
    )
    evening = seed_schedule(
        parking,
        "SCH-02",
        day_kind="weekday",
        first_minute="1080",
        last_minute="1320",
        headway_minutes="45",
    )
    # 1080..1320 every 45: departures at 1080,1125,...,1305.
    assert evening["departures"] == 6
    assert evening["last_departure_minute"] == 1305
    parking_error(
        parking,
        "invalid_schedule_window",
        "schedule-add",
        "SCH-03",
        *flags(
            route="RT-01",
            day_kind="weekend",
            first_minute="900",
            last_minute="900",
            headway_minutes="30",
        ),
        exit_code=2,
    )
    assert parking_ok(parking, "route-list")[0]["schedules_count"] == 2


def test_run_driver_vehicle_overlap_and_suspended_route(parking: Cli) -> None:
    seed_route(parking)
    seed_member(parking, "M-02")
    run = seed_run(parking)
    assert run["scheduled_minutes"] == 40
    assert run["status"] == "scheduled"
    # Same driver or same vehicle, overlapping window: refused.
    for driver, vehicle in (("M-01", "BUS-02"), ("M-02", "BUS-01")):
        parking_error(
            parking,
            "run_overlap",
            "run-add",
            "RUN-02",
            *flags(
                route="RT-01",
                driver=driver,
                vehicle_code=vehicle,
                scheduled_start=f"{DAY}T08:20",
                scheduled_end=f"{DAY}T09:00",
                seats="40",
            ),
        )
    # Touching windows do not overlap: the next run may depart at
    # the minute the first was due back.
    seed_run(parking, "RUN-02", scheduled_start=f"{DAY}T08:40", scheduled_end=f"{DAY}T09:20")
    seed_route(parking, "RT-02", status="suspended")

    def late_run_error(error: str, route: str) -> None:
        parking_error(
            parking,
            error,
            "run-add",
            "RUN-03",
            *flags(
                route=route,
                driver="M-02",
                vehicle_code="BUS-03",
                scheduled_start=f"{DAY}T10:00",
                scheduled_end=f"{DAY}T10:40",
                seats="40",
            ),
        )

    late_run_error("route_suspended", "RT-02")
    parking.ok("member", "update", "M-02", "--status", "inactive")
    late_run_error("member_not_active", "RT-01")


def test_run_completion_delay_passengers_and_cancel(parking: Cli) -> None:
    seed_route(parking)
    seed_run(parking)
    parking_error(
        parking,
        "alighted_exceeds_boarded",
        "run-complete",
        "RUN-01",
        *flags(actual_start=f"{DAY}T08:20", actual_end=f"{DAY}T09:05", boarded="10", alighted="11"),
        exit_code=2,
    )
    done = finish_run(parking)
    assert done["status"] == "completed"
    assert done["delay_minutes"] == 20
    assert done["actual_minutes"] == 45
    assert done["passengers_aboard_end"] == 2
    parking_error(
        parking,
        "invalid_state_transition",
        "run-complete",
        "RUN-01",
        "--actual-start",
        f"{DAY}T08:20",
        "--actual-end",
        f"{DAY}T09:05",
    )
    # An early departure keeps its signed negative delay.
    seed_run(parking, "RUN-02", scheduled_start=f"{DAY}T09:30", scheduled_end=f"{DAY}T10:10")
    early = finish_early_run(parking)
    assert early["delay_minutes"] == -5
    seed_run(parking, "RUN-03", scheduled_start=f"{DAY}T11:00", scheduled_end=f"{DAY}T11:40")
    parking_error(
        parking,
        "cancelled_run_passengers",
        "run-complete",
        "RUN-03",
        "--cancelled",
        "--boarded",
        "3",
        exit_code=2,
    )
    cancelled = parking_ok(parking, "run-complete", "RUN-03", "--cancelled")
    assert cancelled["status"] == "cancelled"
    assert cancelled["actual_start"] is None
    completed = parking_ok(parking, "run-list", "--status", "completed")
    assert [row["code"] for row in completed] == ["RUN-01", "RUN-02"]


def test_incident_resolve_and_tow_closes_entry(parking: Cli) -> None:
    seed_entry(parking)
    incident = seed_incident(parking, plate="XY987", severity="major")
    assert incident["status"] == "open"
    assert parking_ok(parking, "lot-show", "LOT-A")["incidents_open"][0]["code"] == "INC-P1"
    parking_error(
        parking,
        "tow_company_required",
        "incident-resolve",
        "INC-P1",
        "--outcome",
        "towed",
        "--resolution",
        "Removed by tow",
        exit_code=2,
    )
    towed = parking_ok(
        parking,
        "incident-resolve",
        "INC-P1",
        *flags(
            tow_fee_cents="12500",
            tow_company="Summit Towing",
            resolved_at=f"{DAY}T12:00",
            resolution="Removed by tow",
            outcome="towed",
        ),
    )
    assert towed["status"] == "towed"
    assert towed["entry_code"] == "ENT-01"
    assert towed["tow_fee_cents"] == 12500
    entry = parking_ok(parking, "entry-list", "--plate", "XY987")[0]
    assert entry["status"] == "towed"
    assert entry["duration_minutes"] == 240
    assert entry["fee_cents"] == 0
    assert parking_ok(parking, "lot-show", "LOT-A")["occupancy"] == 0
    parking_error(
        parking,
        "invalid_state_transition",
        "incident-resolve",
        "INC-P1",
        "--outcome",
        "resolved",
        "--resolution",
        "Again",
    )
    seed_incident(parking, "INC-P2", kind="spill", description="Fuel sheen near drain")
    resolved = parking_ok(
        parking,
        "incident-resolve",
        "INC-P2",
        "--outcome",
        "resolved",
        "--resolution",
        "Absorbent applied and swept",
        "--resolved-at",
        f"{DAY}T09:30",
    )
    assert resolved["status"] == "resolved"
    assert resolved["tow_fee_cents"] == 0
    assert parking_ok(parking, "incident-list", "--status", "open") == []


def test_route_stop_schedule_and_run_filters(parking: Cli) -> None:
    seed_route(parking)
    seed_route(parking, "RT-02", name="Village Loop", status="suspended")
    seed_stop(parking, name="Base Lodge", lot="LOT-A")
    seed_stop(parking, "STP-02", name="Village", sequence="2", minute_offset="18")
    odd = seed_schedule(parking, first_minute="445", last_minute="1000", headway_minutes="40")
    # 445 + 13*40 = 965 is the last whole headway inside 1000.
    assert odd["departures"] == 14
    assert odd["last_departure_minute"] == 965
    assert odd["window_minutes"] == 555
    active = parking_ok(parking, "route-list", "--status", "active")
    assert [row["code"] for row in active] == ["RT-01"]
    searched = parking_ok(parking, "route-list", "--search", "village")
    assert [row["code"] for row in searched] == ["RT-02"]
    at_lot = parking_ok(parking, "stop-list", "--lot", "LOT-A")
    assert [row["code"] for row in at_lot] == ["STP-01"]
    seed_run(parking)
    seed_run(parking, "RUN-02", scheduled_start=f"{DAY}T09:30", scheduled_end=f"{DAY}T10:10")
    by_driver = parking_ok(
        parking, "run-list", "--driver", "M-01", "--from-on", DAY, "--to-on", DAY
    )
    assert [row["code"] for row in by_driver] == ["RUN-01", "RUN-02"]
    assert by_driver[0]["driver_name"] == "Member M-01"
    assert by_driver[0]["vehicle_code"] == "BUS-01"
    assert parking_ok(parking, "run-list", "--from-on", "2026-02-01") == []
    seed_incident(parking, kind="violation", severity="critical", plate="BAD-01")
    critical = parking_ok(parking, "incident-list", "--severity", "critical")
    assert [row["code"] for row in critical] == ["INC-P1"]
    assert critical[0]["plate"] == "BAD-01"
    by_kind = parking_ok(parking, "incident-list", "--kind", "violation", "--lot", "LOT-A")
    assert by_kind[0]["status"] == "open"
