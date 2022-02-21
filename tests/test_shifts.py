"""Shift creation, assignment rules, and roster behaviour."""

from __future__ import annotations

import json

from conftest import Cli, seed_member, seed_zone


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
        "--zone",
        "T-01",
        "--starts-at",
        starts,
        "--ends-at",
        ends,
        "--min-staff",
        min_staff,
    )


def test_shift_creation_and_roster(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    shift = _shift(cli)
    assert shift["assigned_count"] == 0
    assert shift["starts_at"] == "2026-12-25T08:00:00"

    assignment = cli.ok("shift", "assign", "S-01", "M-01", "--role", "lead")
    assert assignment == {
        "id": 1,
        "shift_code": "S-01",
        "member_code": "M-01",
        "assignment_role": "lead",
        "status": "assigned",
    }
    shown = cli.ok("shift", "show", "S-01")
    assert shown["assigned_count"] == 1
    assert shown["roster"][0]["member_name"] == "Member M-01"


def test_shift_window_validation(cli: Cli) -> None:
    seed_zone(cli)
    code, _, err = cli.json(
        "shift",
        "add",
        "S-01",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-12-25T16:00",
        "--ends-at",
        "2026-12-25T08:00",
    )
    assert code == 2
    assert json.loads(err)["error"] == "shift_window_invalid"

    code, _, err = cli.json(
        "shift",
        "add",
        "S-02",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-12-25T00:00",
        "--ends-at",
        "2026-12-26T01:00",
    )
    assert code == 2
    assert json.loads(err)["error"] == "shift_too_long"

    code, _, err = cli.json(
        "shift",
        "add",
        "S-03",
        "--zone",
        "T-99",
        "--starts-at",
        "2026-12-25T08:00",
        "--ends-at",
        "2026-12-25T16:00",
    )
    assert code == 1
    assert json.loads(err)["error"] == "zone_not_found"


def test_assignment_requires_valid_certification(cli: Cli) -> None:
    seed_zone(cli)
    # Patrol cert only: enough for patroller, not for lead or medic.
    seed_member(cli, certs=("patrol",))
    _shift(cli)
    code, _, err = cli.json("shift", "assign", "S-01", "M-01", "--role", "lead")
    assert code == 1
    payload = json.loads(err)
    assert payload["error"] == "certification_not_valid"
    assert "first_aid" in payload["message"]
    assert cli.ok("shift", "assign", "S-01", "M-01", "--role", "patroller")["status"] == "assigned"


def test_assignment_rejects_expired_certification(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, expires_on="2026-12-24")  # lapses the day before the shift
    _shift(cli)
    code, _, err = cli.json("shift", "assign", "S-01", "M-01", "--role", "patroller")
    assert code == 1
    assert json.loads(err)["error"] == "certification_not_valid"


def test_assignment_overlap_conflict(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    _shift(cli, "S-01")
    _shift(cli, "S-02", starts="2026-12-25T12:00", ends="2026-12-25T20:00")
    _shift(cli, "S-03", starts="2026-12-25T16:00", ends="2026-12-25T20:00")
    cli.ok("shift", "assign", "S-01", "M-01", "--role", "lead")

    code, _, err = cli.json("shift", "assign", "S-02", "M-01", "--role", "lead")
    assert code == 1
    assert json.loads(err)["error"] == "schedule_conflict"

    # Back-to-back shifts touch but do not overlap.
    assert cli.ok("shift", "assign", "S-03", "M-01", "--role", "lead")["status"] == "assigned"

    # Declining the first assignment frees the overlapping window.
    cli.ok("shift", "assignment-status", "S-01", "M-01", "declined")
    cli.ok("shift", "assignment-status", "S-03", "M-01", "declined")
    assert cli.ok("shift", "assign", "S-02", "M-01", "--role", "lead")["status"] == "assigned"


def test_assignment_inactive_member_and_cancelled_shift(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    _shift(cli)
    cli.ok("member", "update", "M-01", "--status", "leave")
    code, _, err = cli.json("shift", "assign", "S-01", "M-01", "--role", "lead")
    assert code == 1
    assert json.loads(err)["error"] == "member_not_active"

    cli.ok("member", "update", "M-01", "--status", "active")
    cli.ok("shift", "status", "S-01", "cancelled")
    code, _, err = cli.json("shift", "assign", "S-01", "M-01", "--role", "lead")
    assert code == 1
    assert json.loads(err)["error"] == "shift_not_assignable"

    code, _, err = cli.json("shift", "status", "S-01", "planned")
    assert code == 1
    assert json.loads(err)["error"] == "shift_cancelled"


def test_assignment_status_not_found(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    _shift(cli)
    code, _, err = cli.json("shift", "assignment-status", "S-01", "M-01", "confirmed")
    assert code == 1
    assert json.loads(err)["error"] == "assignment_not_found"


def test_shift_list_window(cli: Cli) -> None:
    seed_zone(cli)
    _shift(cli, "S-01")
    _shift(cli, "S-02", starts="2026-12-26T08:00", ends="2026-12-26T16:00")
    rows = cli.ok("shift", "list", "--from", "2026-12-26T00:00", "--to", "2026-12-27T00:00")
    assert [row["code"] for row in rows] == ["S-02"]
