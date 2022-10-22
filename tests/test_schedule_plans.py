"""Patrol schedule plans: approval, discard, and plan listing."""

from __future__ import annotations

from conftest import Cli, flags
from test_schedule_inputs import FRI, THU, _generate, _patroller, _requirement, _scenario


def test_plan_range_and_lookup_errors(zone_cli: Cli) -> None:
    too_long = zone_cli.error(
        "schedule",
        "plan-generate",
        "P-01",
        *flags(starts_on=THU, ends_on="2027-01-07"),
        exit_code=2,
    )
    assert too_long == "plan_range_too_long"
    backwards = zone_cli.error(
        "schedule", "plan-generate", "P-01", *flags(starts_on=FRI, ends_on=THU), exit_code=2
    )
    assert backwards == "date_range_invalid"
    plan = _generate(zone_cli)
    assert plan["slots"] == 0
    duplicate = zone_cli.error("schedule", "plan-generate", "P-01", "--starts-on", THU)
    assert duplicate == "duplicate_plan_code"
    assert zone_cli.error("schedule", "plan-show", "P-99") == "plan_not_found"
    no_slot = zone_cli.error(
        "schedule", "plan-explain", "P-01", *flags(requirement="R-01", date=THU)
    )
    assert no_slot == "requirement_not_found"
    _requirement(zone_cli)
    missing_seat = zone_cli.error(
        "schedule", "plan-explain", "P-01", *flags(requirement="R-01", date=THU)
    )
    assert missing_seat == "plan_slot_not_found"
    listed = zone_cli.ok("schedule", "plan-list", "--status", "draft")
    assert [row["code"] for row in listed] == ["P-01"]
    fairness = zone_cli.ok("schedule", "plan-fairness", "P-01")
    assert fairness["members_assigned"] == 0
    assert fairness["spread_minutes"] == 0
    gaps_code, gaps, _ = zone_cli.json("schedule", "plan-gaps", "P-01")
    assert (gaps_code, gaps) == (0, [])


def test_approve_creates_grouped_shift(cli: Cli) -> None:
    _scenario(cli, ("M-01", "M-02"), {"min_count": "2"}, generate=True)
    approved = cli.ok("schedule", "plan-approve", "P-01")
    assert approved["status"] == "approved"
    assert approved["shifts_created"] == ["P-01-R-01-1224"]
    assert {row["shift_code"] for row in approved["assignments"]} == {"P-01-R-01-1224"}
    shift = cli.ok("shift", "show", "P-01-R-01-1224")
    assert shift["min_staff"] == 2
    assert shift["assigned_count"] == 2
    assert [row["member_code"] for row in shift["roster"]] == ["M-01", "M-02"]
    assert cli.error("schedule", "plan-approve", "P-01") == "invalid_state_transition"


def test_approve_rolls_back_when_member_blocked(cli: Cli) -> None:
    _scenario(cli)
    _generate(cli)
    cli.ok(
        "availability",
        "add",
        "M-01",
        *flags(kind="unavailable", starts_at=f"{THU}T00:00", ends_at="2026-12-25T00:00"),
    )
    assert cli.error("schedule", "plan-approve", "P-01") == "member_unavailable"
    plan = cli.ok("schedule", "plan-show", "P-01")
    assert plan["status"] == "draft"
    assert cli.ok("shift", "list") == []


def test_discard_draft(cli: Cli) -> None:
    _scenario(cli, generate=True)
    discarded = cli.ok("schedule", "plan-discard", "P-01")
    assert discarded["status"] == "discarded"
    assert cli.error("schedule", "plan-approve", "P-01") == "invalid_state_transition"
    assert cli.error("schedule", "plan-discard", "P-01") == "invalid_state_transition"


def test_approve_shift_code_collision_gets_suffix(cli: Cli) -> None:
    _scenario(cli)
    cli.ok(
        "shift",
        "add",
        "P-01-R-01-1224",
        *flags(zone="T-01", starts_at="2026-12-27T08:00", ends_at="2026-12-27T16:00"),
    )
    _generate(cli)
    approved = cli.ok("schedule", "plan-approve", "P-01")
    assert approved["shifts_created"] == ["P-01-R-01-1224-2"]


def test_approve_long_codes_use_compact_shift_code(zone_cli: Cli) -> None:
    _patroller(zone_cli, "M-01")
    _requirement(zone_cli, "REQUIREMENT-LONG-CODE-01")
    _generate(zone_cli, code="PLAN-LONG-CODE-0001")
    approved = zone_cli.ok("schedule", "plan-approve", "PLAN-LONG-CODE-0001")
    assert approved["shifts_created"] == ["PL1R1D261224"]
    shift = zone_cli.ok("shift", "show", "PL1R1D261224")
    assert shift["assigned_count"] == 1


def test_plan_list_status_filters(cli: Cli) -> None:
    _scenario(cli)
    _generate(cli, code="P-01")
    _generate(cli, code="P-02")
    _generate(cli, code="P-03")
    cli.ok("schedule", "plan-approve", "P-01")
    cli.ok("schedule", "plan-discard", "P-02")
    approved = cli.ok("schedule", "plan-list", "--status", "approved")
    discarded = cli.ok("schedule", "plan-list", "--status", "discarded")
    drafts = cli.ok("schedule", "plan-list", "--status", "draft")
    assert [row["code"] for row in approved] == ["P-01"]
    assert [row["code"] for row in discarded] == ["P-02"]
    assert [row["code"] for row in drafts] == ["P-03"]
    assert approved[0]["force_approved"] is False
    assert approved[0]["approved_at"] is not None


def test_normal_priority_gap_approves_without_force(cli: Cli) -> None:
    plan = _scenario(cli, requirement={"min_count": "2", "priority": "normal"}, generate=True)
    assert (plan["filled"], plan["unfilled"], plan["blocking_unfilled"]) == (1, 1, 0)
    code, approved, _ = cli.json("schedule", "plan-approve", "P-01")
    assert code == 1
    assert approved["force_approved"] is False
    assert approved["shifts_created"] == ["P-01-R-01-1224"]
    shift = cli.ok("shift", "show", "P-01-R-01-1224")
    assert (shift["min_staff"], shift["assigned_count"]) == (2, 1)
    assert shift["notes"] == "Schedule plan P-01 requirement R-01"


def test_plan_exactly_fourteen_days(cli: Cli) -> None:
    plan = _scenario(
        cli,
        requirement={"weekdays": "thu"},
        generate=True,
        ends="2027-01-06",
    )
    assert [row["on_date"] for row in plan["assignments"]] == [THU, "2026-12-31"]
    assert plan["ends_on"] == "2027-01-06"
