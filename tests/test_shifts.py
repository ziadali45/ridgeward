"""Shift creation, assignment rules, and roster behaviour."""

from __future__ import annotations

import json

from conftest import Cli, flags, seed_member, seed_zone


def _shift(
    cli: Cli,
    code: str = "S-01",
    starts: str = "2026-12-25T08:00",
    ends: str = "2026-12-25T16:00",
    min_staff: str = "2",
) -> object:
    return cli.ok(
        "shift",
        "add",
        code,
        *flags(zone="T-01", starts_at=starts, ends_at=ends, min_staff=min_staff),
    )


def test_shift_creation_and_roster(zone_member_cli: Cli) -> None:
    shift = _shift(zone_member_cli)
    assert shift["assigned_count"] == 0
    assert shift["starts_at"] == "2026-12-25T08:00:00"

    assignment = zone_member_cli.ok("shift", "assign", "S-01", "M-01", "--role", "lead")
    assert assignment == {
        "id": 1,
        "shift_code": "S-01",
        "member_code": "M-01",
        "assignment_role": "lead",
        "status": "assigned",
    }
    shown = zone_member_cli.ok("shift", "show", "S-01")
    assert shown["assigned_count"] == 1
    assert shown["roster"][0]["member_name"] == "Member M-01"


def test_shift_window_validation(zone_cli: Cli) -> None:
    assert (
        zone_cli.error(
            "shift",
            "add",
            "S-01",
            *flags(zone="T-01", starts_at="2026-12-25T16:00", ends_at="2026-12-25T08:00"),
            exit_code=2,
        )
        == "shift_window_invalid"
    )

    assert (
        zone_cli.error(
            "shift",
            "add",
            "S-02",
            *flags(zone="T-01", starts_at="2026-12-25T00:00", ends_at="2026-12-26T01:00"),
            exit_code=2,
        )
        == "shift_too_long"
    )

    assert (
        zone_cli.error(
            "shift",
            "add",
            "S-03",
            *flags(zone="T-99", starts_at="2026-12-25T08:00", ends_at="2026-12-25T16:00"),
        )
        == "zone_not_found"
    )


def test_assignment_requires_valid_certification(zone_cli: Cli) -> None:
    # Patrol cert only: enough for patroller, not for lead or medic.
    seed_member(zone_cli, certs=("patrol",))
    _shift(zone_cli)
    code, _, err = zone_cli.json("shift", "assign", "S-01", "M-01", "--role", "lead")
    assert code == 1
    payload = json.loads(err)
    assert payload["error"] == "certification_not_valid"
    assert "first_aid" in payload["message"]
    assert (
        zone_cli.ok("shift", "assign", "S-01", "M-01", "--role", "patroller")["status"]
        == "assigned"
    )


def test_assignment_rejects_expired_certification(zone_cli: Cli) -> None:
    seed_member(zone_cli, expires_on="2026-12-24")  # lapses the day before the shift
    _shift(zone_cli)
    assert (
        zone_cli.error("shift", "assign", "S-01", "M-01", "--role", "patroller")
        == "certification_not_valid"
    )


def test_assignment_overlap_conflict(zone_member_cli: Cli) -> None:
    _shift(zone_member_cli, "S-01")
    _shift(zone_member_cli, "S-02", starts="2026-12-25T12:00", ends="2026-12-25T20:00")
    _shift(zone_member_cli, "S-03", starts="2026-12-25T16:00", ends="2026-12-25T20:00")
    zone_member_cli.ok("shift", "assign", "S-01", "M-01", "--role", "lead")

    assert (
        zone_member_cli.error("shift", "assign", "S-02", "M-01", "--role", "lead")
        == "schedule_conflict"
    )

    # Back-to-back shifts touch but do not overlap.
    assert (
        zone_member_cli.ok("shift", "assign", "S-03", "M-01", "--role", "lead")["status"]
        == "assigned"
    )

    # Declining the first assignment frees the overlapping window.
    zone_member_cli.ok("shift", "assignment-status", "S-01", "M-01", "declined")
    zone_member_cli.ok("shift", "assignment-status", "S-03", "M-01", "declined")
    assert (
        zone_member_cli.ok("shift", "assign", "S-02", "M-01", "--role", "lead")["status"]
        == "assigned"
    )


def test_assignment_inactive_member_and_cancelled_shift(zone_member_cli: Cli) -> None:
    _shift(zone_member_cli)
    zone_member_cli.ok("member", "update", "M-01", "--status", "leave")
    assert (
        zone_member_cli.error("shift", "assign", "S-01", "M-01", "--role", "lead")
        == "member_not_active"
    )

    zone_member_cli.ok("member", "update", "M-01", "--status", "active")
    zone_member_cli.ok("shift", "status", "S-01", "cancelled")
    assert (
        zone_member_cli.error("shift", "assign", "S-01", "M-01", "--role", "lead")
        == "shift_not_assignable"
    )

    assert zone_member_cli.error("shift", "status", "S-01", "planned") == "shift_cancelled"


def test_assignment_status_not_found(zone_member_cli: Cli) -> None:
    _shift(zone_member_cli)
    assert (
        zone_member_cli.error("shift", "assignment-status", "S-01", "M-01", "confirmed")
        == "assignment_not_found"
    )


def test_shift_list_window(zone_cli: Cli) -> None:
    _shift(zone_cli, "S-01")
    _shift(zone_cli, "S-02", starts="2026-12-26T08:00", ends="2026-12-26T16:00")
    rows = zone_cli.ok("shift", "list", "--from", "2026-12-26T00:00", "--to", "2026-12-27T00:00")
    assert [row["code"] for row in rows] == ["S-02"]


def _declared_shift(cli: Cli, **window: str) -> None:
    seed_zone(cli, "T-01")
    seed_member(cli, "M-01", role="lead")
    _shift(cli, "S-01")
    cli.ok(
        "schedule",
        "availability-add",
        *flags(member="M-01", date="2026-12-25", kind="unavailable", **window),
    )


def test_assignment_honours_declared_unavailability(cli: Cli) -> None:
    _declared_shift(cli)
    # A planner declaration for the shift date blocks hand assignment too.
    refused = cli.error("shift", "assign", "S-01", "M-01", "--role", "lead")
    assert refused == "member_unavailable"
    shown = cli.ok("shift", "show", "S-01")
    assert (shown["assigned_count"], shown["roster"]) == (0, [])


def test_assignment_ignores_non_overlapping_declared_window(cli: Cli) -> None:
    _declared_shift(cli, start_time="18:00", end_time="20:00")
    assignment = cli.ok("shift", "assign", "S-01", "M-01", "--role", "lead")
    assert assignment["status"] == "assigned"
