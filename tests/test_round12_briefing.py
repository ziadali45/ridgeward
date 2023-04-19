"""Dashboard, gauges, and briefing for lodge, banquet, loyalty."""

from __future__ import annotations

import pytest

import banquet_support
import lodge_support
import loyalty_support
from conftest import Cli, briefing_payload, day_offset, seeded_cli

_COUNTS = {
    "lodge_properties_open": 1,
    "lodge_rooms_ready": 1,
    "lodge_rooms_occupied": 1,
    "lodge_arrivals_today": 1,
    "lodge_housekeeping_overdue": 1,
    "lodge_rooms_out_of_service": 1,
    "banquet_spaces_open": 1,
    "banquet_bookings_today": 1,
    "banquet_enquiries_without_coordinator": 1,
    "banquet_milestones_overdue": 1,
    "banquet_spaces_maintenance": 1,
    "loyalty_members_active": 1,
    "loyalty_campaigns_live": 1,
    "loyalty_points_outstanding": 150,
    "loyalty_points_expiring_soon": 100,
    "loyalty_suspended_balance_points": 50,
}
_EXPIRY = ""


def _seed(cli: Cli) -> None:
    global _EXPIRY
    today, yesterday, tomorrow = day_offset(0), day_offset(-1), day_offset(1)
    lodge_support.seed_property(cli)
    lodge_support.seed_room_type(cli)
    for code in ("RM-101", "RM-102", "RM-103", "RM-104"):
        lodge_support.seed_room(cli, code)
    lodge_support.ready_room(cli, "RM-101")
    lodge_support.ready_room(cli, "RM-104")
    lodge_support.lodge_ok(
        cli, "room-update", "RM-103", "--status", "maintenance", "--reason", "burst pipe"
    )
    lodge_support.seed_task(cli, "HK-02", room="RM-102", due_on=yesterday)
    for code, guest in (("RES-01", "Ana Rey"), ("RES-02", "Bo Lind"), ("RES-03", "Cy Doe")):
        lodge_support.seed_reservation(
            cli, code, guest=guest, check_in_on=today, check_out_on=day_offset(2)
        )
        lodge_support.confirm(cli, code)
    lodge_support.check_in(cli, "RES-01", "RM-101", at=f"{today}T15:00")
    lodge_support.lodge_ok(
        cli,
        "reservation-status",
        "RES-03",
        "no_show",
        "--at",
        f"{today}T20:00",
        "--reason",
        "never arrived",
    )
    banquet_support.seed_banquet_base(cli)
    banquet_support.seed_booking(
        cli, starts_at=f"{today}T16:00", ends_at=f"{today}T23:00", coordinator=None
    )
    banquet_support.seed_milestone(cli, due_on=yesterday)
    banquet_support.open_space(cli, "HALL-02")
    banquet_support.banquet_ok(
        cli, "space-update", "HALL-02", "--status", "maintenance", "--reason", "roof work"
    )
    loyalty_support.seed_tiers(cli)
    loyalty_support.seed_member_account(cli)
    loyalty_support.seed_member_account(
        cli, "BEN", name="Ben Rey", email="ben@example.com", enrolled_on=today
    )
    earn = loyalty_support.earn_points(cli, "EARN-01", "100", day_offset(-340), expiry_months="12")
    _EXPIRY = str(earn["expires_on"])
    loyalty_support.earn_points(cli, "EARN-02", "50", today, member="BEN")
    loyalty_support.loyalty_ok(
        cli, "member-update", "BEN", "--status", "suspended", "--reason", "fraud check"
    )
    loyalty_support.seed_campaign(
        cli, "LIVE", source="dining", starts_on=yesterday, ends_on=tomorrow
    )


@pytest.fixture()
def hill(cli: Cli) -> Cli:
    return seeded_cli(cli, _seed)


def test_dashboard_and_gauges(hill: Cli) -> None:
    board = hill.ok("dashboard")
    assert {key: board[key] for key in _COUNTS} == _COUNTS
    gauges = hill.ok("metrics")["gauges"]
    assert gauges["lodge_housekeeping_overdue"] == 1
    assert gauges["banquet_milestones_overdue"] == 1
    assert gauges["loyalty_points_expiring_soon"] == 100
    assert gauges["loyalty_suspended_balance_points"] == 50
    code, out, err = hill.run("metrics", "--format", "prometheus")
    assert code == 0, err
    for line in (
        "ridgeward_lodge_housekeeping_overdue 1",
        "ridgeward_banquet_milestones_overdue 1",
        "ridgeward_loyalty_points_expiring_soon 100",
        "ridgeward_loyalty_suspended_balance_points 50",
        "# TYPE ridgeward_loyalty_points_expiring_soon gauge",
    ):
        assert line in out


def test_briefing_attention_exact(hill: Cli) -> None:
    today, yesterday = day_offset(0), day_offset(-1)
    payload = briefing_payload(hill, 1)
    assert payload["quiet"] is False
    rows = [
        ("lodge", "HK-02", f"turnover housekeeping for RM-102 was due {yesterday} and is pending"),
        ("lodge", "RM-103", "room is maintenance: burst pipe"),
        ("lodge", "RES-03", f"Cy Doe did not arrive for check-in {today}"),
        ("banquet", "MS-01", f"menu_final milestone for BK-01 was due {yesterday}"),
        (
            "banquet",
            "BK-01",
            f"Ana Rey enquiry for {today}T16:00:00 has no coordinator assigned",
        ),
        ("banquet", "HALL-02", "space is in maintenance: roof work"),
        ("loyalty", "EARN-01", f"100 points for ANA expire {_EXPIRY}"),
        ("loyalty", "BEN", "suspended member still holds 50 points"),
    ]
    assert payload["attention"] == [
        {"area": area, "item": item, "detail": detail} for area, item, detail in rows
    ]
    assert payload["attention_count"] == 8
    header = payload["header"]
    for key, value in _COUNTS.items():
        if key in {
            "lodge_rooms_occupied",
            "lodge_rooms_out_of_service",
            "banquet_spaces_maintenance",
            "loyalty_suspended_balance_points",
        }:
            assert key not in header
        else:
            assert header[key] == value, key


def test_counts_start_at_zero_and_briefing_is_quiet(cli: Cli) -> None:
    board = cli.ok("dashboard")
    assert {key: board[key] for key in _COUNTS} == dict.fromkeys(_COUNTS, 0)
    payload = briefing_payload(cli, 0)
    assert payload["quiet"] is True
    assert payload["attention"] == []


def test_settled_work_clears_attention(hill: Cli) -> None:
    today = day_offset(0)
    lodge_support.lodge_ok(
        hill, "housekeeping-status", "HK-02", "in_progress", "--at", f"{today}T08:00"
    )
    lodge_support.lodge_ok(
        hill,
        "housekeeping-status",
        "HK-02",
        "cleaned",
        "--at",
        f"{today}T08:35",
        "--actual-minutes",
        "35",
    )
    lodge_support.lodge_ok(
        hill, "housekeeping-status", "HK-02", "inspected", "--at", f"{today}T08:40"
    )
    banquet_support.banquet_ok(hill, "milestone-complete", "MS-01", "--at", f"{today}T10:00")
    banquet_support.banquet_ok(hill, "booking-update", "BK-01", "--coordinator", "CO-01")
    loyalty_support.loyalty_ok(hill, "earn-void", "EARN-01", "--reason", "till error")
    loyalty_support.loyalty_ok(hill, "member-update", "BEN", "--status", "active")
    payload = briefing_payload(hill, 1)
    items = [(row["area"], row["item"]) for row in payload["attention"]]
    assert items == [("lodge", "RM-103"), ("lodge", "RES-03"), ("banquet", "HALL-02")]
    board = hill.ok("dashboard")
    assert board["lodge_housekeeping_overdue"] == 0
    assert board["banquet_milestones_overdue"] == 0
    assert board["loyalty_points_expiring_soon"] == 0
    assert board["loyalty_suspended_balance_points"] == 0
