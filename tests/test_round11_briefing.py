"""Dashboard, metrics, and briefing surface for the round-11 areas.

Register exports and imports live in test_round11_integration;
this file pins how the kids club, spa, and fleet workshop appear
in the shared operational counts and the morning attention list.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

import fleet_support
import kids_support
import spa_support
from conftest import Cli, briefing_payload, day_offset, flags, seeded_cli

_NEW_COUNTS_TEXT = (
    "kids_rooms_open kids_enrolled_today kids_present_today "
    "kids_open_rooms_without_lead kids_unnotified_incidents_today "
    "spa_rooms_open spa_pools_open spa_pools_open_without_check "
    "spa_bookings_today spa_water_out_of_range_today vehicles_in_service "
    "vehicles_out_of_service fleet_work_orders_open "
    "fleet_work_orders_critical_open fleet_service_overdue fleet_inspections_open"
)
_NEW_COUNTS: tuple[str, ...] = tuple(_NEW_COUNTS_TEXT.split())


def _seed_operational(cli: Cli) -> None:
    """A working hill with exactly one problem of each new kind.

    Nine preschoolers are enrolled in the open Cubs room under one
    lead, so the ratio breaches; one child is present and one
    incident stands unnotified. The spa holds one unconfirmed
    booking, a pool opened yesterday with no check today, and an
    out-of-range check at the closed second pool. The cat sits at
    its oil interval with a critical work order and an open
    inspection; the sled is out of service.
    """
    today = day_offset(0)
    yesterday = day_offset(-1)
    birth = (date.fromisoformat(today) - timedelta(days=1640)).isoformat()
    kids_support.seed_kids_base(cli)
    cli.ok(
        "kids",
        "carer-assign",
        *flags(room="CUBS", member="M-01", role="lead", duty_date=today, at=f"{today}T08:30"),
    )
    cli.ok("kids", "room-status", "CUBS", "open", "--on", today)
    for index in range(1, 10):
        kids_support.seed_enrolment(
            cli,
            f"ENR-{index:02d}",
            child=f"Child {index}",
            birth_date=birth,
            session_date=today,
        )
    kids_support.check_in(cli, "ENR-01", at=f"{today}T09:05")
    kids_support.seed_incident(cli, occurred_at=f"{today}T12:00")
    spa_support.seed_therapist(cli)
    spa_support.seed_shift(cli, starts_at=f"{today}T08:00", ends_at=f"{today}T16:00")
    spa_support.open_room(cli)
    spa_support.seed_treatment(cli)
    spa_support.seed_booking(cli, starts_at=f"{today}T09:00")
    spa_support.seed_room(cli, "POOL-01", name="Main Pool", zone="wet", kind="pool", capacity="20")
    spa_support.water_check(cli, at=f"{yesterday}T07:00")
    spa_support.spa_ok(
        cli, "room-update", "POOL-01", "--status", "open", "--at", f"{yesterday}T08:05"
    )
    spa_support.seed_room(cli, "POOL-02", name="Kids Pool", zone="wet", kind="pool", capacity="10")
    spa_support.water_check(cli, chlorine="5", room="POOL-02", at=f"{today}T07:00")
    fleet_support.seed_vehicle(cli, name="Big Cat")
    fleet_support.seed_vehicle(
        cli,
        "SM-01",
        name="Patrol Sled",
        kind="snowmobile",
        odometer_km="3000",
        engine_hours="400",
        status="out_of_service",
    )
    fleet_support.seed_schedule(cli)
    fleet_support.reading(cli, engine_hours="2250")
    fleet_support.seed_work(cli, priority="critical")
    fleet_support.seed_inspection(cli)


@pytest.fixture()
def hill(cli: Cli) -> Cli:
    """The round-11 operational hill every count/briefing test starts from."""
    return seeded_cli(cli, _seed_operational)


_EXPECTED_COUNTS = {
    "kids_rooms_open": 1,
    "kids_enrolled_today": 9,
    "kids_present_today": 1,
    "kids_open_rooms_without_lead": 0,
    "kids_unnotified_incidents_today": 1,
    "spa_rooms_open": 2,
    "spa_pools_open": 1,
    "spa_pools_open_without_check": 1,
    "spa_bookings_today": 1,
    "spa_water_out_of_range_today": 1,
    "vehicles_in_service": 1,
    "vehicles_out_of_service": 1,
    "fleet_work_orders_open": 1,
    "fleet_work_orders_critical_open": 1,
    "fleet_service_overdue": 1,
    "fleet_inspections_open": 1,
}


def test_dashboard_counts_kids_spa_fleet(hill: Cli) -> None:
    board = hill.ok("dashboard")
    assert {key: board[key] for key in _EXPECTED_COUNTS} == _EXPECTED_COUNTS


def test_metrics_gauges_kids_spa_fleet(hill: Cli) -> None:
    gauges = hill.ok("metrics")["gauges"]
    for key in (
        "kids_unnotified_incidents_today",
        "spa_pools_open_without_check",
        "fleet_work_orders_open",
        "fleet_service_overdue",
    ):
        assert gauges[key] == 1, key
    code, out, err = hill.run("metrics", "--format", "prometheus")
    assert code == 0, err
    assert "ridgeward_kids_unnotified_incidents_today 1" in out
    assert "ridgeward_spa_pools_open_without_check 1" in out
    assert "ridgeward_fleet_work_orders_open 1" in out
    assert "ridgeward_fleet_service_overdue 1" in out
    assert "# TYPE ridgeward_fleet_service_overdue gauge" in out


def test_briefing_attention_exact(hill: Cli) -> None:
    today = day_offset(0)
    payload = briefing_payload(hill, 1)
    assert payload["quiet"] is False
    assert payload["attention"] == [
        {
            "area": "kids",
            "item": "CUBS",
            "detail": (
                "1 children present and 9 enrolled with 1 carers "
                "(1 leads) breaches the preschool ratio"
            ),
        },
        {
            "area": "kids",
            "item": "KINC-01",
            "detail": (
                f"minor illness for Child 1 in CUBS at {today}T12:00:00 "
                "with the parent not notified"
            ),
        },
        {
            "area": "spa",
            "item": "POOL-01",
            "detail": "Main Pool is open without an in-range water check today",
        },
        {
            "area": "spa",
            "item": "BK-01",
            "detail": (
                f"Ana Rey party of 1 in RM-01 at {today}T09:00:00 "
                "is booked but not confirmed"
            ),
        },
        {
            "area": "fleet",
            "item": "SVC-OIL",
            "detail": "engine_oil service for CAT-01 is overdue (remaining hours 0, km None)",
        },
        {
            "area": "fleet",
            "item": "WO-01",
            "detail": (
                f"critical work order on CAT-01 since {today}: "
                "Hydraulic hose weeping at the blade ram"
            ),
        },
    ]
    assert payload["attention_count"] == 6
    header = payload["header"]
    for key in _EXPECTED_COUNTS:
        if key in (
            "kids_open_rooms_without_lead",
            "spa_pools_open",
            "spa_water_out_of_range_today",
            "fleet_work_orders_critical_open",
            "fleet_inspections_open",
        ):
            continue  # dashboard-only counts stay off the header
        assert header[key] == _EXPECTED_COUNTS[key], key
    board = hill.ok("dashboard")
    assert all(board[key] == value for key, value in header.items())


def test_round11_counts_start_at_zero_and_briefing_is_quiet(cli: Cli) -> None:
    board = cli.ok("dashboard")
    assert {key: board[key] for key in _NEW_COUNTS} == dict.fromkeys(_NEW_COUNTS, 0)
    gauges = cli.ok("metrics")["gauges"]
    assert gauges["kids_unnotified_incidents_today"] == 0
    assert gauges["spa_pools_open_without_check"] == 0
    assert gauges["fleet_work_orders_open"] == 0
    assert gauges["fleet_service_overdue"] == 0
    payload = briefing_payload(cli, 0)
    assert payload["quiet"] is True
    assert payload["attention"] == []
    assert payload["header"]["kids_rooms_open"] == 0
    assert payload["header"]["fleet_service_overdue"] == 0


def test_dashboard_counts_exclude_settled_work(hill: Cli) -> None:
    """Notified, checked, confirmed, and completed clear counts."""
    today = day_offset(0)
    hill.ok("kids", "incident-notify", "KINC-01", "--at", f"{today}T12:30")
    assert hill.ok("dashboard")["kids_unnotified_incidents_today"] == 0
    assert hill.ok("metrics")["gauges"]["kids_unnotified_incidents_today"] == 0
    spa_support.water_check(hill, at=f"{today}T07:30")
    assert hill.ok("dashboard")["spa_pools_open_without_check"] == 0
    spa_support.confirm_booking(hill)
    fleet_support.ok(hill, "service-complete", "SVC-OIL", cost_cents="45000", done_on=today)
    board = hill.ok("dashboard")
    assert board["fleet_service_overdue"] == 0
    assert board["spa_bookings_today"] == 1  # confirmed is still live
    payload = briefing_payload(hill, 1)
    items = [(row["area"], row["item"]) for row in payload["attention"]]
    # The ratio breach and the critical work order still stand.
    assert items == [("kids", "CUBS"), ("fleet", "WO-01")]
