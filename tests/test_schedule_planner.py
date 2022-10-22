"""Patrol schedule planner: generation, eligibility, fairness, coverage."""

from __future__ import annotations

from conftest import Cli, flags, seed_member, seed_zone
from test_schedule_inputs import (
    FRI,
    THU,
    _declare,
    _existing_shift,
    _explain,
    _generate,
    _patroller,
    _requirement,
    _scenario,
)


def test_generate_prefers_preferred_declaration(cli: Cli) -> None:
    _scenario(cli, ("M-01", "M-02"))
    _declare(cli, "M-02", "preferred", start_time="08:00", end_time="16:00")
    plan = _generate(cli)
    assert plan["filled"] == 1
    assert plan["assignments"][0]["member_code"] == "M-02"
    explanation = _explain(cli)
    seat = explanation["seats"][0]
    assert seat["status"] == "filled"
    assert seat["rejection_counts"] == {
        "unavailable": 0,
        "no_cert": 0,
        "overlap": 0,
        "rest": 0,
        "max_hours": 0,
    }
    results = {candidate["member"]: candidate["result"] for candidate in seat["candidates"]}
    assert results == {"M-01": "eligible_not_chosen", "M-02": "assigned"}


def test_generate_fairness_rotates_across_days(cli: Cli) -> None:
    plan = _scenario(cli, ("M-01", "M-02"), {"weekdays": "thu,fri"}, generate=True, ends=FRI)
    assert [row["member_code"] for row in plan["assignments"]] == ["M-01", "M-02"]
    fairness = cli.ok("schedule", "plan-fairness", "P-01")
    assert fairness["members_assigned"] == 2
    assert fairness["total_minutes"] == 960
    assert fairness["spread_minutes"] == 0
    assert fairness["mean_minutes"] == 480.0
    assert fairness["members"][0]["roles"] == {"patroller": 1}
    assert fairness["members"][0]["hours"] == 8.0


def test_unfilled_no_cert_blocks_approval_until_forced(zone_cli: Cli) -> None:
    _patroller(zone_cli, "M-01")
    _requirement(zone_cli, role="medic", priority="high")
    exit_code, plan, _ = zone_cli.json("schedule", "plan-generate", "P-01", "--starts-on", THU)
    assert exit_code == 1
    assert plan["unfilled"] == 1
    assert plan["blocking_unfilled"] == 1
    gaps_code, gaps, _ = zone_cli.json("schedule", "plan-gaps", "P-01")
    assert gaps_code == 1
    assert gaps[0]["rejection_counts"]["no_cert"] == 1
    coverage_code, coverage, _ = zone_cli.json("schedule", "plan-coverage", "P-01")
    assert coverage_code == 1
    assert coverage == [
        {
            "zone_code": "T-01",
            "role": "medic",
            "required": 1,
            "filled": 0,
            "unfilled": 1,
            "fill_pct": 0.0,
        }
    ]
    assert zone_cli.error("schedule", "plan-approve", "P-01") == "plan_has_blocking_gaps"
    approve_code, approved, _ = zone_cli.json("schedule", "plan-approve", "P-01", "--force")
    assert approve_code == 1
    assert approved["status"] == "approved"
    assert approved["force_approved"] is True
    assert approved["shifts_created"] == []
    assert (
        zone_cli.error("schedule", "plan-approve", "P-01", "--force") == "invalid_state_transition"
    )
    assert zone_cli.error("schedule", "plan-discard", "P-01") == "invalid_state_transition"


def test_unavailable_and_partial_window_rejections(cli: Cli) -> None:
    _scenario(cli, ("M-01", "M-02"))
    _declare(cli, "M-01", "unavailable")
    _declare(cli, "M-02", "available", start_time="10:00", end_time="18:00")
    plan = _generate(cli)
    assert plan["unfilled"] == 1
    seat = _explain(cli)["seats"][0]
    assert seat["rejection_counts"]["unavailable"] == 2
    details = {candidate["member"]: candidate["detail"] for candidate in seat["candidates"]}
    assert "declared unavailable" in details["M-01"]
    assert "does not cover" in details["M-02"]


def test_roster_block_counts_as_unavailable(cli: Cli) -> None:
    _scenario(cli)
    cli.ok(
        "availability",
        "add",
        "M-01",
        *flags(kind="time_off", starts_at=f"{THU}T00:00", ends_at="2026-12-26T00:00"),
    )
    plan = _generate(cli)
    assert plan["unfilled"] == 1
    seat = _explain(cli)["seats"][0]
    assert seat["candidates"][0]["result"] == "unavailable"
    assert "time_off block" in seat["candidates"][0]["detail"]


def test_overlap_with_existing_shift(cli: Cli) -> None:
    _scenario(cli, ("M-01", "M-02"))
    _existing_shift(cli, "S-01", f"{THU}T12:00", f"{THU}T20:00")
    plan = _generate(cli)
    assert plan["assignments"][0]["member_code"] == "M-02"
    seat = _explain(cli)["seats"][0]
    results = {candidate["member"]: candidate["result"] for candidate in seat["candidates"]}
    assert results["M-01"] == "overlap"


def test_rest_gap_and_role_override(cli: Cli) -> None:
    _scenario(cli)
    _existing_shift(cli, "S-01", "2026-12-23T18:00", "2026-12-24T02:00")
    plan = _generate(cli)
    assert plan["unfilled"] == 1
    seat = _explain(cli)["seats"][0]
    assert seat["rejection_counts"]["rest"] == 1
    assert "6h rest" in seat["candidates"][0]["detail"]
    cli.ok("schedule", "rest-set", *flags(role="patroller", min_rest_hours="4"))
    second = _generate(cli, code="P-02")
    assert second["filled"] == 1


def test_consecutive_days_limit(cli: Cli) -> None:
    _scenario(cli)
    cli.ok("schedule", "rest-set", "--max-consecutive-days", "2")
    _existing_shift(cli, "S-01", "2026-12-22T08:00", "2026-12-22T16:00")
    _existing_shift(cli, "S-02", "2026-12-23T08:00", "2026-12-23T16:00")
    plan = _generate(cli)
    assert plan["unfilled"] == 1
    seat = _explain(cli)["seats"][0]
    assert seat["candidates"][0]["result"] == "rest"
    assert "day 3 in a row" in seat["candidates"][0]["detail"]


def test_max_hours_in_seven_days(cli: Cli) -> None:
    _scenario(cli)
    cli.ok("schedule", "rest-set", "--max-hours-7d", "8")
    _existing_shift(cli, "S-01", "2026-12-21T08:00", "2026-12-21T16:00")
    plan = _generate(cli)
    assert plan["unfilled"] == 1
    seat = _explain(cli)["seats"][0]
    assert seat["rejection_counts"]["max_hours"] == 1
    assert "16h in 7 days" in seat["candidates"][0]["detail"]


def test_priority_wins_competing_seats(zone_cli: Cli) -> None:
    seed_member(zone_cli, "M-01", role="lead")
    _requirement(zone_cli, "R-LOW", role="patroller", priority="low")
    _requirement(zone_cli, "R-CRIT", role="lead", priority="critical")
    plan = _generate(zone_cli)
    by_requirement = {row["requirement_code"]: row for row in plan["assignments"]}
    assert by_requirement["R-CRIT"]["member_code"] == "M-01"
    assert by_requirement["R-LOW"]["status"] == "unfilled"
    seat = _explain(zone_cli, requirement="R-LOW")["seats"][0]
    assert seat["rejection_counts"]["overlap"] == 1
    gaps = zone_cli.json("schedule", "plan-gaps", "P-01")[1]
    assert [gap["requirement_code"] for gap in gaps] == ["R-LOW"]


def test_min_count_seats_and_shortfall(zone_cli: Cli) -> None:
    _patroller(zone_cli, "M-01")
    _patroller(zone_cli, "M-02")
    _requirement(zone_cli, min_count="3")
    plan = _generate(zone_cli)
    assert plan["slots"] == 3
    assert plan["filled"] == 2
    assert [row["member_code"] for row in plan["assignments"]] == ["M-01", "M-02", None]
    seat_three = _explain(zone_cli)["seats"][2]
    assert seat_three["rejection_counts"]["overlap"] == 2


def test_suspended_requirement_and_inactive_member(zone_cli: Cli) -> None:
    _patroller(zone_cli, "M-01")
    _requirement(zone_cli, "R-01")
    _requirement(zone_cli, "R-02", role="medic")
    zone_cli.ok("schedule", "requirement-status", "R-02", "suspended")
    zone_cli.ok("member", "update", "M-01", "--status", "leave")
    plan = _generate(zone_cli)
    assert plan["slots"] == 1
    assert plan["unfilled"] == 1
    seat = _explain(zone_cli)["seats"][0]
    assert seat["candidates"][0]["detail"] == "member is leave, not active"


def test_expired_certification_rejected(zone_cli: Cli) -> None:
    seed_member(zone_cli, "M-01", role="patroller", certs=("patrol",), expires_on="2026-12-23")
    _requirement(zone_cli)
    plan = _generate(zone_cli)
    assert plan["unfilled"] == 1
    assert _explain(zone_cli)["seats"][0]["rejection_counts"]["no_cert"] == 1


def test_date_range_requirement_applies_inside_range(zone_cli: Cli) -> None:
    _patroller(zone_cli, "M-01")
    _requirement(zone_cli, weekdays="", starts_on=FRI, ends_on="2026-12-26")
    plan = _generate(zone_cli, ends="2026-12-27")
    assert [row["on_date"] for row in plan["assignments"]] == [FRI, "2026-12-26"]


def test_rostered_minutes_break_fairness_tie(zone_cli: Cli) -> None:
    _patroller(zone_cli, "M-01")
    _patroller(zone_cli, "M-02")
    _requirement(zone_cli, weekdays="fri")
    _existing_shift(zone_cli, "S-01", f"{THU}T08:00", f"{THU}T16:00")
    plan = _generate(zone_cli, ends=FRI)
    assert plan["assignments"][0]["member_code"] == "M-02"


def test_generation_is_deterministic(zone_cli: Cli) -> None:
    _patroller(zone_cli, "M-01")
    _patroller(zone_cli, "M-02")
    _requirement(zone_cli, weekdays="thu,fri", min_count="2")
    first = _generate(zone_cli, code="P-01", ends=FRI)
    second = _generate(zone_cli, code="P-02", ends=FRI)
    first_members = [row["member_code"] for row in first["assignments"]]
    second_members = [row["member_code"] for row in second["assignments"]]
    assert first_members == second_members == ["M-01", "M-02", "M-01", "M-02"]


def test_coverage_groups_by_zone_and_role(zone_cli: Cli) -> None:
    seed_zone(zone_cli, "T-02", kind="lift")
    _patroller(zone_cli, "M-01")
    seed_member(zone_cli, "M-02", role="medic", certs=("first_aid", "advanced_medical"))
    _requirement(zone_cli, "R-01")
    _requirement(zone_cli, "R-02", zone="T-02", role="medic", start_time="09:00", end_time="17:00")
    _generate(zone_cli)
    coverage = zone_cli.ok("schedule", "plan-coverage", "P-01")
    assert coverage == [
        {
            "zone_code": "T-01",
            "role": "patroller",
            "required": 1,
            "filled": 1,
            "unfilled": 0,
            "fill_pct": 100.0,
        },
        {
            "zone_code": "T-02",
            "role": "medic",
            "required": 1,
            "filled": 1,
            "unfilled": 0,
            "fill_pct": 100.0,
        },
    ]


def test_dispatcher_role_needs_dispatch_certification(zone_cli: Cli) -> None:
    seed_member(zone_cli, "M-01", role="dispatcher", certs=("patrol",))
    seed_member(zone_cli, "M-02", role="dispatcher", certs=("dispatch",))
    _requirement(zone_cli, role="dispatcher", start_time="06:00", end_time="14:00")
    plan = _generate(zone_cli)
    assert plan["assignments"][0]["member_code"] == "M-02"
    assert plan["assignments"][0]["starts_at"] == f"{THU}T06:00:00"
    seat = _explain(zone_cli)["seats"][0]
    assert seat["rejection_counts"]["no_cert"] == 1


def test_all_day_preferred_and_covering_available(cli: Cli) -> None:
    _scenario(cli, ("M-01", "M-02"))
    _declare(cli, "M-01", "available", start_time="07:00", end_time="17:00")
    _declare(cli, "M-02", "preferred")
    plan = _generate(cli)
    assert plan["assignments"][0]["member_code"] == "M-02"
    rows = cli.ok("schedule", "availability-list", "--kind", "preferred")
    assert [row["member_code"] for row in rows] == ["M-02"]
    assert rows[0]["start_time"] is None


def test_rest_before_a_future_shift(cli: Cli) -> None:
    _scenario(cli)
    _existing_shift(cli, "S-01", f"{THU}T20:00", "2026-12-25T04:00")
    plan = _generate(cli)
    assert plan["unfilled"] == 1
    seat = _explain(cli)["seats"][0]
    assert seat["candidates"][0]["result"] == "rest"
    assert "4h rest before shift S-01" in seat["candidates"][0]["detail"]


def test_max_hours_accumulates_across_plan_days(zone_cli: Cli) -> None:
    _patroller(zone_cli, "M-01")
    _requirement(zone_cli, weekdays="mon,tue,wed,thu,fri,sat,sun")
    zone_cli.ok("schedule", "rest-set", "--max-consecutive-days", "7")
    plan = _generate(zone_cli, ends="2026-12-30")
    statuses = [row["status"] for row in plan["assignments"]]
    assert statuses == ["filled"] * 6 + ["unfilled"]
    last = _explain(zone_cli, on_date="2026-12-30")["seats"][0]
    assert last["rejection_counts"]["max_hours"] == 1


def test_consecutive_limit_inside_one_plan(zone_cli: Cli) -> None:
    _patroller(zone_cli, "M-01")
    _requirement(zone_cli, weekdays="thu,fri,sat")
    zone_cli.ok("schedule", "rest-set", "--max-consecutive-days", "2")
    plan = _generate(zone_cli, ends="2026-12-26")
    assert [row["status"] for row in plan["assignments"]] == ["filled", "filled", "unfilled"]
    saturday = _explain(zone_cli, on_date="2026-12-26")["seats"][0]
    assert saturday["candidates"][0]["result"] == "rest"


def test_same_time_requirements_take_zone_order(zone_cli: Cli) -> None:
    seed_zone(zone_cli, "T-02", kind="bowl")
    _patroller(zone_cli, "M-01")
    _requirement(zone_cli, "R-02", zone="T-02")
    _requirement(zone_cli, "R-01", zone="T-01")
    plan = _generate(zone_cli)
    by_requirement = {row["requirement_code"]: row["status"] for row in plan["assignments"]}
    assert by_requirement == {"R-01": "filled", "R-02": "unfilled"}


def test_gaps_sorted_by_priority(zone_cli: Cli) -> None:
    _requirement(zone_cli, "R-LOW", priority="low")
    _requirement(zone_cli, "R-CRIT", priority="critical")
    _requirement(zone_cli, "R-MID", priority="normal")
    plan = _generate(zone_cli)
    assert plan["unfilled"] == 3
    gaps = zone_cli.json("schedule", "plan-gaps", "P-01")[1]
    assert [gap["requirement_code"] for gap in gaps] == ["R-CRIT", "R-MID", "R-LOW"]
    assert all(gap["rejection_counts"]["unavailable"] == 0 for gap in gaps)


def test_no_members_means_zero_rejection_counts(zone_cli: Cli) -> None:
    _requirement(zone_cli)
    plan = _generate(zone_cli)
    assert plan["unfilled"] == 1
    seat = _explain(zone_cli)["seats"][0]
    assert seat["candidates"] == []
    assert sum(seat["rejection_counts"].values()) == 0


def test_fairness_spread_with_uneven_windows(zone_cli: Cli) -> None:
    _patroller(zone_cli, "M-01")
    _patroller(zone_cli, "M-02")
    _requirement(zone_cli, "R-01", end_time="12:00")
    _requirement(zone_cli, "R-02", start_time="12:00", end_time="20:00")
    zone_cli.ok("schedule", "rest-set", "--min-rest-hours", "0")
    plan = _generate(zone_cli)
    assert plan["filled"] == 2
    fairness = zone_cli.ok("schedule", "plan-fairness", "P-01")
    assert fairness["min_minutes"] == 240
    assert fairness["max_minutes"] == 480
    assert fairness["spread_minutes"] == 240
    assert fairness["spread_hours"] == 4.0


def test_partial_coverage_percentage(cli: Cli) -> None:
    _scenario(cli, requirement={"min_count": "2"}, generate=True)
    coverage = cli.json("schedule", "plan-coverage", "P-01")[1]
    assert coverage[0]["fill_pct"] == 50.0
    assert coverage[0]["required"] == 2
    assert coverage[0]["filled"] == 1


def test_explain_filled_seat_exits_zero(cli: Cli) -> None:
    _scenario(cli, generate=True)
    code, payload, _ = cli.json(
        "schedule", "plan-explain", "P-01", *flags(requirement="R-01", date=THU)
    )
    assert code == 0
    assert payload["seats"][0]["member_code"] == "M-01"
    assert payload["plan_code"] == "P-01"
    assert payload["on_date"] == THU


def test_explanation_candidates_sorted_by_member_code(cli: Cli) -> None:
    _scenario(cli, ("M-03", "M-01", "M-02"), {"min_count": "2"}, generate=True)
    explanation = _explain(cli)
    first_seat = explanation["seats"][0]
    assert [c["member"] for c in first_seat["candidates"]] == ["M-01", "M-02", "M-03"]
    second_seat = explanation["seats"][1]
    assert second_seat["member_code"] == "M-02"
    results = {c["member"]: c["result"] for c in second_seat["candidates"]}
    assert results == {"M-01": "overlap", "M-02": "assigned", "M-03": "eligible_not_chosen"}


def test_weekend_requirement_over_two_weeks(cli: Cli) -> None:
    plan = _scenario(
        cli,
        ("M-01", "M-02"),
        {"weekdays": "sat,sun"},
        generate=True,
        ends="2027-01-03",
    )
    dates = [row["on_date"] for row in plan["assignments"]]
    assert dates == ["2026-12-26", "2026-12-27", "2027-01-02", "2027-01-03"]
    assert [row["member_code"] for row in plan["assignments"]] == ["M-01", "M-02", "M-01", "M-02"]
