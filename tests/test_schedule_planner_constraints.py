"""Schedule planner eligibility: certifications, rest, hours, and rejection reasons."""

import test_schedule_inputs as inputs
from conftest import Cli, flags, seed_member


def test_unfilled_no_cert_blocks_approval_until_forced(zone_cli: Cli) -> None:
    inputs._patroller(zone_cli, "M-01")
    inputs._requirement(zone_cli, role="medic", priority="high")
    exit_code, plan, _ = zone_cli.json(
        "schedule", "plan-generate", "P-01", "--starts-on", inputs.THU
    )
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
    inputs._scenario(cli, ("M-01", "M-02"))
    inputs._declare(cli, "M-01", "unavailable")
    inputs._declare(cli, "M-02", "available", start_time="10:00", end_time="18:00")
    plan = inputs._generate(cli)
    assert plan["unfilled"] == 1
    seat = inputs._explain(cli)["seats"][0]
    assert seat["rejection_counts"]["unavailable"] == 2
    details = {candidate["member"]: candidate["detail"] for candidate in seat["candidates"]}
    assert "declared unavailable" in details["M-01"]
    assert "does not cover" in details["M-02"]


def test_roster_block_counts_as_unavailable(cli: Cli) -> None:
    inputs._scenario(cli)
    cli.ok(
        "availability",
        "add",
        "M-01",
        *flags(kind="time_off", starts_at=f"{inputs.THU}T00:00", ends_at="2026-12-26T00:00"),
    )
    plan = inputs._generate(cli)
    assert plan["unfilled"] == 1
    seat = inputs._explain(cli)["seats"][0]
    assert seat["candidates"][0]["result"] == "unavailable"
    assert "time_off block" in seat["candidates"][0]["detail"]


def test_overlap_with_existing_shift(cli: Cli) -> None:
    inputs._scenario(cli, ("M-01", "M-02"))
    inputs._existing_shift(cli, "S-01", f"{inputs.THU}T12:00", f"{inputs.THU}T20:00")
    plan = inputs._generate(cli)
    assert plan["assignments"][0]["member_code"] == "M-02"
    seat = inputs._explain(cli)["seats"][0]
    results = {candidate["member"]: candidate["result"] for candidate in seat["candidates"]}
    assert results["M-01"] == "overlap"


def test_rest_gap_and_role_override(cli: Cli) -> None:
    inputs._scenario(cli)
    inputs._existing_shift(cli, "S-01", "2026-12-23T18:00", "2026-12-24T02:00")
    plan = inputs._generate(cli)
    assert plan["unfilled"] == 1
    seat = inputs._explain(cli)["seats"][0]
    assert seat["rejection_counts"]["rest"] == 1
    assert "6h rest" in seat["candidates"][0]["detail"]
    cli.ok("schedule", "rest-set", *flags(role="patroller", min_rest_hours="4"))
    second = inputs._generate(cli, code="P-02")
    assert second["filled"] == 1


def test_consecutive_days_limit(cli: Cli) -> None:
    inputs._scenario(cli)
    cli.ok("schedule", "rest-set", "--max-consecutive-days", "2")
    inputs._existing_shift(cli, "S-01", "2026-12-22T08:00", "2026-12-22T16:00")
    inputs._existing_shift(cli, "S-02", "2026-12-23T08:00", "2026-12-23T16:00")
    plan = inputs._generate(cli)
    assert plan["unfilled"] == 1
    seat = inputs._explain(cli)["seats"][0]
    assert seat["candidates"][0]["result"] == "rest"
    assert "day 3 in a row" in seat["candidates"][0]["detail"]


def test_max_hours_in_seven_days(cli: Cli) -> None:
    inputs._scenario(cli)
    cli.ok("schedule", "rest-set", "--max-hours-7d", "8")
    inputs._existing_shift(cli, "S-01", "2026-12-21T08:00", "2026-12-21T16:00")
    plan = inputs._generate(cli)
    assert plan["unfilled"] == 1
    seat = inputs._explain(cli)["seats"][0]
    assert seat["rejection_counts"]["max_hours"] == 1
    assert "16h in 7 days" in seat["candidates"][0]["detail"]


def test_suspended_requirement_and_inactive_member(zone_cli: Cli) -> None:
    inputs._patroller(zone_cli, "M-01")
    inputs._requirement(zone_cli, "R-01")
    inputs._requirement(zone_cli, "R-02", role="medic")
    zone_cli.ok("schedule", "requirement-status", "R-02", "suspended")
    zone_cli.ok("member", "update", "M-01", "--status", "leave")
    plan = inputs._generate(zone_cli)
    assert plan["slots"] == 1
    assert plan["unfilled"] == 1
    seat = inputs._explain(zone_cli)["seats"][0]
    assert seat["candidates"][0]["detail"] == "member is leave, not active"


def test_expired_certification_rejected(zone_cli: Cli) -> None:
    seed_member(zone_cli, "M-01", role="patroller", certs=("patrol",), expires_on="2026-12-23")
    inputs._requirement(zone_cli)
    plan = inputs._generate(zone_cli)
    assert plan["unfilled"] == 1
    assert inputs._explain(zone_cli)["seats"][0]["rejection_counts"]["no_cert"] == 1


def test_date_range_requirement_applies_inside_range(zone_cli: Cli) -> None:
    inputs._patroller(zone_cli, "M-01")
    inputs._requirement(zone_cli, weekdays="", starts_on=inputs.FRI, ends_on="2026-12-26")
    plan = inputs._generate(zone_cli, ends="2026-12-27")
    assert [row["on_date"] for row in plan["assignments"]] == [inputs.FRI, "2026-12-26"]


def test_dispatcher_role_needs_dispatch_certification(zone_cli: Cli) -> None:
    seed_member(zone_cli, "M-01", role="dispatcher", certs=("patrol",))
    seed_member(zone_cli, "M-02", role="dispatcher", certs=("dispatch",))
    inputs._requirement(zone_cli, role="dispatcher", start_time="06:00", end_time="14:00")
    plan = inputs._generate(zone_cli)
    assert plan["assignments"][0]["member_code"] == "M-02"
    assert plan["assignments"][0]["starts_at"] == f"{inputs.THU}T06:00:00"
    seat = inputs._explain(zone_cli)["seats"][0]
    assert seat["rejection_counts"]["no_cert"] == 1


def test_rest_before_a_future_shift(cli: Cli) -> None:
    inputs._scenario(cli)
    inputs._existing_shift(cli, "S-01", f"{inputs.THU}T20:00", "2026-12-25T04:00")
    plan = inputs._generate(cli)
    assert plan["unfilled"] == 1
    seat = inputs._explain(cli)["seats"][0]
    assert seat["candidates"][0]["result"] == "rest"
    assert "4h rest before shift S-01" in seat["candidates"][0]["detail"]


def test_max_hours_accumulates_across_plan_days(zone_cli: Cli) -> None:
    inputs._patroller(zone_cli, "M-01")
    inputs._requirement(zone_cli, weekdays="mon,tue,wed,thu,fri,sat,sun")
    zone_cli.ok("schedule", "rest-set", "--max-consecutive-days", "7")
    plan = inputs._generate(zone_cli, ends="2026-12-30")
    statuses = [row["status"] for row in plan["assignments"]]
    assert statuses == ["filled"] * 6 + ["unfilled"]
    last = inputs._explain(zone_cli, on_date="2026-12-30")["seats"][0]
    assert last["rejection_counts"]["max_hours"] == 1


def test_consecutive_limit_inside_one_plan(zone_cli: Cli) -> None:
    inputs._patroller(zone_cli, "M-01")
    inputs._requirement(zone_cli, weekdays="thu,fri,sat")
    zone_cli.ok("schedule", "rest-set", "--max-consecutive-days", "2")
    plan = inputs._generate(zone_cli, ends="2026-12-26")
    assert [row["status"] for row in plan["assignments"]] == ["filled", "filled", "unfilled"]
    saturday = inputs._explain(zone_cli, on_date="2026-12-26")["seats"][0]
    assert saturday["candidates"][0]["result"] == "rest"


def test_no_members_means_zero_rejection_counts(zone_cli: Cli) -> None:
    inputs._requirement(zone_cli)
    plan = inputs._generate(zone_cli)
    assert plan["unfilled"] == 1
    seat = inputs._explain(zone_cli)["seats"][0]
    assert seat["candidates"] == []
    assert sum(seat["rejection_counts"].values()) == 0


def test_explain_filled_seat_exits_zero(cli: Cli) -> None:
    inputs._scenario(cli, generate=True)
    code, payload, _ = cli.json(
        "schedule", "plan-explain", "P-01", *flags(requirement="R-01", date=inputs.THU)
    )
    assert code == 0
    assert payload["seats"][0]["member_code"] == "M-01"
    assert payload["plan_code"] == "P-01"
    assert payload["on_date"] == inputs.THU


def test_explanation_candidates_sorted_by_member_code(cli: Cli) -> None:
    inputs._scenario(cli, ("M-03", "M-01", "M-02"), {"min_count": "2"}, generate=True)
    explanation = inputs._explain(cli)
    first_seat = explanation["seats"][0]
    assert [c["member"] for c in first_seat["candidates"]] == ["M-01", "M-02", "M-03"]
    second_seat = explanation["seats"][1]
    assert second_seat["member_code"] == "M-02"
    results = {c["member"]: c["result"] for c in second_seat["candidates"]}
    assert results == {"M-01": "overlap", "M-02": "assigned", "M-03": "eligible_not_chosen"}
