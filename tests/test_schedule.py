"""Patrol scheduling: requirements, availability, rest rules, planner."""

from __future__ import annotations

from conftest import Cli, flags, seed_member, seed_zone

THU = "2026-12-24"
FRI = "2026-12-25"


def _requirement(cli: Cli, code: str = "R-01", **overrides: str) -> object:
    values: dict[str, str] = {"zone": "T-01", "role": "patroller", "weekdays": "thu"}
    if "starts_on" in overrides and "weekdays" not in overrides:
        del values["weekdays"]
    values.update(overrides)
    return cli.ok("schedule", "requirement-add", code, *flags(**values))


def _generate(cli: Cli, code: str = "P-01", starts: str = THU, ends: str | None = None) -> object:
    exit_code, payload, err = cli.json(
        "schedule", "plan-generate", code, *flags(starts_on=starts, ends_on=ends)
    )
    assert exit_code in (0, 1), err
    return payload


def _declare(cli: Cli, member: str, kind: str, on_date: str = THU, **window: str) -> object:
    return cli.ok(
        "schedule",
        "availability-add",
        *flags(member=member, date=on_date, kind=kind, **window),
    )


def _explain(cli: Cli, requirement: str = "R-01", on_date: str = THU) -> object:
    _, payload, _ = cli.json(
        "schedule", "plan-explain", "P-01", *flags(requirement=requirement, date=on_date)
    )
    return payload


def _patroller(cli: Cli, code: str) -> None:
    seed_member(cli, code, role="patroller", certs=("patrol",))


def _scenario(
    cli: Cli,
    members: tuple[str, ...] = ("M-01",),
    requirement: dict[str, str] | None = None,
    *,
    generate: bool = False,
    ends: str | None = None,
) -> object:
    """Seed zone T-01, patrollers, and requirement R-01 in one call."""
    seed_zone(cli)
    for code in members:
        _patroller(cli, code)
    _requirement(cli, **(requirement or {}))
    return _generate(cli, ends=ends) if generate else None


def test_requirement_crud_and_filters(cli: Cli) -> None:
    seed_zone(cli)
    seed_zone(cli, "T-02", kind="lift")
    created = _requirement(cli, min_count="2", priority="high", weekdays="fri,thu")
    assert created["weekdays"] == ["thu", "fri"]
    assert created["min_count"] == 2
    assert created["status"] == "active"
    assert created["starts_on"] is None
    _requirement(cli, "R-02", zone="T-02", role="medic", weekdays="sat")
    assert [row["code"] for row in cli.ok("schedule", "requirement-list")] == ["R-01", "R-02"]
    by_zone = cli.ok("schedule", "requirement-list", "--zone", "T-02")
    assert [row["code"] for row in by_zone] == ["R-02"]
    by_role = cli.ok("schedule", "requirement-list", "--role", "patroller", "--priority", "high")
    assert [row["code"] for row in by_role] == ["R-01"]
    shown = cli.ok("schedule", "requirement-show", "R-02")
    assert shown["zone_code"] == "T-02"
    suspended = cli.ok("schedule", "requirement-status", "R-02", "suspended")
    assert suspended["status"] == "suspended"
    active = cli.ok("schedule", "requirement-list", "--status", "active")
    assert [row["code"] for row in active] == ["R-01"]
    assert cli.ok("schedule", "requirement-status", "R-02", "active")["status"] == "active"
    assert (
        cli.error("schedule", "requirement-status", "R-02", "active", exit_code=2) == "no_changes"
    )
    assert cli.error("schedule", "requirement-show", "R-99") == "requirement_not_found"
    assert (
        cli.error(
            "schedule", "requirement-add", "R-01", *flags(zone="T-01", role="medic", weekdays="mon")
        )
        == "duplicate_requirement_code"
    )


def test_requirement_validation(cli: Cli) -> None:
    seed_zone(cli)
    cases = [
        ({"weekdays": "thu", "starts_on": THU, "ends_on": FRI}, "requirement_schedule_ambiguous"),
        ({"weekdays": ""}, "requirement_schedule_missing"),
        ({"starts_on": THU}, "requirement_schedule_missing"),
        ({"weekdays": "funday"}, "invalid_weekday"),
        ({"weekdays": "thu,thursday"}, "invalid_weekday"),
        (
            {"weekdays": "thu", "start_time": "16:00", "end_time": "08:00"},
            "requirement_window_invalid",
        ),
        ({"weekdays": "thu", "start_time": "8:00"}, "invalid_time"),
        ({"weekdays": "thu", "start_time": "24:00"}, "invalid_time"),
        ({"weekdays": "thu", "min_count": "0"}, "out_of_range"),
        ({"starts_on": FRI, "ends_on": THU}, "date_range_invalid"),
    ]
    for index, (overrides, expected) in enumerate(cases):
        values: dict[str, str] = {"zone": "T-01", "role": "patroller"}
        values.update({key: value for key, value in overrides.items() if value})
        error = cli.error(
            "schedule", "requirement-add", f"R-{index:02d}", *flags(**values), exit_code=2
        )
        assert error == expected, overrides
    missing_zone = cli.error(
        "schedule", "requirement-add", "R-99", *flags(zone="T-99", role="medic", weekdays="mon")
    )
    assert missing_zone == "zone_not_found"


def test_availability_declarations_and_conflicts(cli: Cli) -> None:
    seed_zone(cli)
    _patroller(cli, "M-01")
    morning = _declare(cli, "M-01", "available", start_time="06:00", end_time="12:00")
    assert morning["start_time"] == "06:00"
    afternoon = _declare(cli, "M-01", "preferred", start_time="12:00", end_time="18:00")
    assert afternoon["kind"] == "preferred"
    overlap = cli.error(
        "schedule",
        "availability-add",
        *flags(member="M-01", date=THU, kind="unavailable", start_time="11:00", end_time="13:00"),
    )
    assert overlap == "availability_conflict"
    all_day = cli.error(
        "schedule", "availability-add", *flags(member="M-01", date=THU, kind="unavailable")
    )
    assert all_day == "availability_conflict"
    rows = cli.ok("schedule", "availability-list", "--member", "M-01", "--date", THU)
    assert [row["kind"] for row in rows] == ["available", "preferred"]
    removed = cli.ok("schedule", "availability-remove", str(morning["id"]))
    assert removed == {"id": morning["id"], "member_code": "M-01", "removed": True}
    assert (
        cli.error("schedule", "availability-remove", str(morning["id"])) == "availability_not_found"
    )
    incomplete = cli.error(
        "schedule",
        "availability-add",
        *flags(member="M-01", date=FRI, kind="available", start_time="06:00"),
        exit_code=2,
    )
    assert incomplete == "availability_window_incomplete"
    backwards = cli.error(
        "schedule",
        "availability-add",
        *flags(member="M-01", date=FRI, kind="available", start_time="12:00", end_time="06:00"),
        exit_code=2,
    )
    assert backwards == "availability_window_invalid"
    unknown = cli.error(
        "schedule", "availability-add", *flags(member="M-99", date=FRI, kind="available")
    )
    assert unknown == "member_not_found"


def test_rest_rules_seeded_partial_and_role_override(cli: Cli) -> None:
    rows = cli.ok("schedule", "rest-list")
    assert rows[0] == {
        "role": "global",
        "min_rest_hours": 12,
        "max_consecutive_days": 5,
        "max_hours_7d": 48,
        "source": "stored",
    }
    assert {row["source"] for row in rows[1:]} == {"global"}
    updated = cli.ok("schedule", "rest-set", "--min-rest-hours", "10")
    assert updated["min_rest_hours"] == 10
    assert updated["max_hours_7d"] == 48
    medic = cli.ok(
        "schedule", "rest-set", *flags(role="medic", max_consecutive_days="3", max_hours_7d="36")
    )
    assert medic == {
        "role": "medic",
        "min_rest_hours": 10,
        "max_consecutive_days": 3,
        "max_hours_7d": 36,
        "source": "stored",
    }
    listed = {row["role"]: row for row in cli.ok("schedule", "rest-list")}
    assert listed["lead"]["min_rest_hours"] == 10
    assert listed["lead"]["source"] == "global"
    assert cli.error("schedule", "rest-set", exit_code=2) == "no_changes"
    assert cli.error("schedule", "rest-set", "--min-rest-hours", "10", exit_code=2) == "no_changes"
    assert cli.error("schedule", "rest-set", "--max-hours-7d", "200", exit_code=2) == "out_of_range"
    assert (
        cli.error("schedule", "rest-set", "--max-consecutive-days", "0", exit_code=2)
        == "out_of_range"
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


def test_unfilled_no_cert_blocks_approval_until_forced(cli: Cli) -> None:
    seed_zone(cli)
    _patroller(cli, "M-01")
    _requirement(cli, role="medic", priority="high")
    exit_code, plan, _ = cli.json("schedule", "plan-generate", "P-01", "--starts-on", THU)
    assert exit_code == 1
    assert plan["unfilled"] == 1
    assert plan["blocking_unfilled"] == 1
    gaps_code, gaps, _ = cli.json("schedule", "plan-gaps", "P-01")
    assert gaps_code == 1
    assert gaps[0]["rejection_counts"]["no_cert"] == 1
    coverage_code, coverage, _ = cli.json("schedule", "plan-coverage", "P-01")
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
    assert cli.error("schedule", "plan-approve", "P-01") == "plan_has_blocking_gaps"
    approve_code, approved, _ = cli.json("schedule", "plan-approve", "P-01", "--force")
    assert approve_code == 1
    assert approved["status"] == "approved"
    assert approved["force_approved"] is True
    assert approved["shifts_created"] == []
    assert cli.error("schedule", "plan-approve", "P-01", "--force") == "invalid_state_transition"
    assert cli.error("schedule", "plan-discard", "P-01") == "invalid_state_transition"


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


def _existing_shift(cli: Cli, code: str, starts: str, ends: str, member: str = "M-01") -> None:
    cli.ok("shift", "add", code, *flags(zone="T-01", starts_at=starts, ends_at=ends))
    cli.ok("shift", "assign", code, member, "--role", "patroller")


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


def test_priority_wins_competing_seats(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01", role="lead")
    _requirement(cli, "R-LOW", role="patroller", priority="low")
    _requirement(cli, "R-CRIT", role="lead", priority="critical")
    plan = _generate(cli)
    by_requirement = {row["requirement_code"]: row for row in plan["assignments"]}
    assert by_requirement["R-CRIT"]["member_code"] == "M-01"
    assert by_requirement["R-LOW"]["status"] == "unfilled"
    seat = _explain(cli, requirement="R-LOW")["seats"][0]
    assert seat["rejection_counts"]["overlap"] == 1
    gaps = cli.json("schedule", "plan-gaps", "P-01")[1]
    assert [gap["requirement_code"] for gap in gaps] == ["R-LOW"]


def test_min_count_seats_and_shortfall(cli: Cli) -> None:
    seed_zone(cli)
    _patroller(cli, "M-01")
    _patroller(cli, "M-02")
    _requirement(cli, min_count="3")
    plan = _generate(cli)
    assert plan["slots"] == 3
    assert plan["filled"] == 2
    assert [row["member_code"] for row in plan["assignments"]] == ["M-01", "M-02", None]
    seat_three = _explain(cli)["seats"][2]
    assert seat_three["rejection_counts"]["overlap"] == 2


def test_suspended_requirement_and_inactive_member(cli: Cli) -> None:
    seed_zone(cli)
    _patroller(cli, "M-01")
    _requirement(cli, "R-01")
    _requirement(cli, "R-02", role="medic")
    cli.ok("schedule", "requirement-status", "R-02", "suspended")
    cli.ok("member", "update", "M-01", "--status", "leave")
    plan = _generate(cli)
    assert plan["slots"] == 1
    assert plan["unfilled"] == 1
    seat = _explain(cli)["seats"][0]
    assert seat["candidates"][0]["detail"] == "member is leave, not active"


def test_expired_certification_rejected(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01", role="patroller", certs=("patrol",), expires_on="2026-12-23")
    _requirement(cli)
    plan = _generate(cli)
    assert plan["unfilled"] == 1
    assert _explain(cli)["seats"][0]["rejection_counts"]["no_cert"] == 1


def test_date_range_requirement_applies_inside_range(cli: Cli) -> None:
    seed_zone(cli)
    _patroller(cli, "M-01")
    _requirement(cli, weekdays="", starts_on=FRI, ends_on="2026-12-26")
    plan = _generate(cli, ends="2026-12-27")
    assert [row["on_date"] for row in plan["assignments"]] == [FRI, "2026-12-26"]


def test_plan_range_and_lookup_errors(cli: Cli) -> None:
    seed_zone(cli)
    too_long = cli.error(
        "schedule",
        "plan-generate",
        "P-01",
        *flags(starts_on=THU, ends_on="2027-01-07"),
        exit_code=2,
    )
    assert too_long == "plan_range_too_long"
    backwards = cli.error(
        "schedule", "plan-generate", "P-01", *flags(starts_on=FRI, ends_on=THU), exit_code=2
    )
    assert backwards == "date_range_invalid"
    plan = _generate(cli)
    assert plan["slots"] == 0
    duplicate = cli.error("schedule", "plan-generate", "P-01", "--starts-on", THU)
    assert duplicate == "duplicate_plan_code"
    assert cli.error("schedule", "plan-show", "P-99") == "plan_not_found"
    no_slot = cli.error("schedule", "plan-explain", "P-01", *flags(requirement="R-01", date=THU))
    assert no_slot == "requirement_not_found"
    _requirement(cli)
    missing_seat = cli.error(
        "schedule", "plan-explain", "P-01", *flags(requirement="R-01", date=THU)
    )
    assert missing_seat == "plan_slot_not_found"
    listed = cli.ok("schedule", "plan-list", "--status", "draft")
    assert [row["code"] for row in listed] == ["P-01"]
    fairness = cli.ok("schedule", "plan-fairness", "P-01")
    assert fairness["members_assigned"] == 0
    assert fairness["spread_minutes"] == 0
    gaps_code, gaps, _ = cli.json("schedule", "plan-gaps", "P-01")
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


def test_rostered_minutes_break_fairness_tie(cli: Cli) -> None:
    seed_zone(cli)
    _patroller(cli, "M-01")
    _patroller(cli, "M-02")
    _requirement(cli, weekdays="fri")
    _existing_shift(cli, "S-01", f"{THU}T08:00", f"{THU}T16:00")
    plan = _generate(cli, ends=FRI)
    assert plan["assignments"][0]["member_code"] == "M-02"


def test_generation_is_deterministic(cli: Cli) -> None:
    seed_zone(cli)
    _patroller(cli, "M-01")
    _patroller(cli, "M-02")
    _requirement(cli, weekdays="thu,fri", min_count="2")
    first = _generate(cli, code="P-01", ends=FRI)
    second = _generate(cli, code="P-02", ends=FRI)
    first_members = [row["member_code"] for row in first["assignments"]]
    second_members = [row["member_code"] for row in second["assignments"]]
    assert first_members == second_members == ["M-01", "M-02", "M-01", "M-02"]


def test_coverage_groups_by_zone_and_role(cli: Cli) -> None:
    seed_zone(cli)
    seed_zone(cli, "T-02", kind="lift")
    _patroller(cli, "M-01")
    seed_member(cli, "M-02", role="medic", certs=("first_aid", "advanced_medical"))
    _requirement(cli, "R-01")
    _requirement(cli, "R-02", zone="T-02", role="medic", start_time="09:00", end_time="17:00")
    _generate(cli)
    coverage = cli.ok("schedule", "plan-coverage", "P-01")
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


def test_schedule_text_output(cli: Cli) -> None:
    seed_zone(cli)
    _requirement(cli)
    code, out, _ = cli.run("schedule", "requirement-list")
    assert code == 0
    assert "R-01" in out
    code, out, _ = cli.run("schedule", "rest-list")
    assert code == 0
    assert "global" in out


def test_dispatcher_role_needs_dispatch_certification(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01", role="dispatcher", certs=("patrol",))
    seed_member(cli, "M-02", role="dispatcher", certs=("dispatch",))
    _requirement(cli, role="dispatcher", start_time="06:00", end_time="14:00")
    plan = _generate(cli)
    assert plan["assignments"][0]["member_code"] == "M-02"
    assert plan["assignments"][0]["starts_at"] == f"{THU}T06:00:00"
    seat = _explain(cli)["seats"][0]
    assert seat["rejection_counts"]["no_cert"] == 1


def test_full_weekday_names_and_notes_stored(cli: Cli) -> None:
    seed_zone(cli)
    created = _requirement(
        cli, weekdays="Thursday,Monday", notes="holiday cover", priority="critical"
    )
    assert created["weekdays"] == ["mon", "thu"]
    assert created["notes"] == "holiday cover"
    assert created["priority"] == "critical"
    assert created["start_time"] == "08:00"
    assert created["end_time"] == "16:00"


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


def test_max_hours_accumulates_across_plan_days(cli: Cli) -> None:
    seed_zone(cli)
    _patroller(cli, "M-01")
    _requirement(cli, weekdays="mon,tue,wed,thu,fri,sat,sun")
    cli.ok("schedule", "rest-set", "--max-consecutive-days", "7")
    plan = _generate(cli, ends="2026-12-30")
    statuses = [row["status"] for row in plan["assignments"]]
    assert statuses == ["filled"] * 6 + ["unfilled"]
    last = _explain(cli, on_date="2026-12-30")["seats"][0]
    assert last["rejection_counts"]["max_hours"] == 1


def test_consecutive_limit_inside_one_plan(cli: Cli) -> None:
    seed_zone(cli)
    _patroller(cli, "M-01")
    _requirement(cli, weekdays="thu,fri,sat")
    cli.ok("schedule", "rest-set", "--max-consecutive-days", "2")
    plan = _generate(cli, ends="2026-12-26")
    assert [row["status"] for row in plan["assignments"]] == ["filled", "filled", "unfilled"]
    saturday = _explain(cli, on_date="2026-12-26")["seats"][0]
    assert saturday["candidates"][0]["result"] == "rest"


def test_same_time_requirements_take_zone_order(cli: Cli) -> None:
    seed_zone(cli)
    seed_zone(cli, "T-02", kind="bowl")
    _patroller(cli, "M-01")
    _requirement(cli, "R-02", zone="T-02")
    _requirement(cli, "R-01", zone="T-01")
    plan = _generate(cli)
    by_requirement = {row["requirement_code"]: row["status"] for row in plan["assignments"]}
    assert by_requirement == {"R-01": "filled", "R-02": "unfilled"}


def test_gaps_sorted_by_priority(cli: Cli) -> None:
    seed_zone(cli)
    _requirement(cli, "R-LOW", priority="low")
    _requirement(cli, "R-CRIT", priority="critical")
    _requirement(cli, "R-MID", priority="normal")
    plan = _generate(cli)
    assert plan["unfilled"] == 3
    gaps = cli.json("schedule", "plan-gaps", "P-01")[1]
    assert [gap["requirement_code"] for gap in gaps] == ["R-CRIT", "R-MID", "R-LOW"]
    assert all(gap["rejection_counts"]["unavailable"] == 0 for gap in gaps)


def test_no_members_means_zero_rejection_counts(cli: Cli) -> None:
    seed_zone(cli)
    _requirement(cli)
    plan = _generate(cli)
    assert plan["unfilled"] == 1
    seat = _explain(cli)["seats"][0]
    assert seat["candidates"] == []
    assert sum(seat["rejection_counts"].values()) == 0


def test_fairness_spread_with_uneven_windows(cli: Cli) -> None:
    seed_zone(cli)
    _patroller(cli, "M-01")
    _patroller(cli, "M-02")
    _requirement(cli, "R-01", end_time="12:00")
    _requirement(cli, "R-02", start_time="12:00", end_time="20:00")
    cli.ok("schedule", "rest-set", "--min-rest-hours", "0")
    plan = _generate(cli)
    assert plan["filled"] == 2
    fairness = cli.ok("schedule", "plan-fairness", "P-01")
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


def test_approve_long_codes_use_compact_shift_code(cli: Cli) -> None:
    seed_zone(cli)
    _patroller(cli, "M-01")
    _requirement(cli, "REQUIREMENT-LONG-CODE-01")
    _generate(cli, code="PLAN-LONG-CODE-0001")
    approved = cli.ok("schedule", "plan-approve", "PLAN-LONG-CODE-0001")
    assert approved["shifts_created"] == ["PL1R1D261224"]
    shift = cli.ok("shift", "show", "PL1R1D261224")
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


def test_mutations_require_actor(cli: Cli) -> None:
    seed_zone(cli)
    error = cli.error(
        "schedule",
        "requirement-add",
        "R-01",
        *flags(zone="T-01", role="patroller", weekdays="thu"),
        actor=None,
        exit_code=2,
    )
    assert error == "actor_required"
    code, payload, _ = cli.json("schedule", "rest-list", actor=None)
    assert code == 0
    assert payload[0]["role"] == "global"


def test_explain_filled_seat_exits_zero(cli: Cli) -> None:
    _scenario(cli, generate=True)
    code, payload, _ = cli.json(
        "schedule", "plan-explain", "P-01", *flags(requirement="R-01", date=THU)
    )
    assert code == 0
    assert payload["seats"][0]["member_code"] == "M-01"
    assert payload["plan_code"] == "P-01"
    assert payload["on_date"] == THU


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


def test_requirement_window_sixteen_hour_boundary(cli: Cli) -> None:
    seed_zone(cli)
    created = _requirement(cli, start_time="00:00", end_time="16:00")
    assert created["end_time"] == "16:00"
    too_long = cli.error(
        "schedule",
        "requirement-add",
        "R-02",
        *flags(zone="T-01", role="patroller", weekdays="thu", start_time="00:00", end_time="16:30"),
        exit_code=2,
    )
    assert too_long == "requirement_window_too_long"


def test_role_rest_rule_survives_global_change(cli: Cli) -> None:
    cli.ok("schedule", "rest-set", *flags(role="medic", min_rest_hours="16"))
    cli.ok("schedule", "rest-set", "--min-rest-hours", "8")
    listed = {row["role"]: row for row in cli.ok("schedule", "rest-list")}
    assert listed["medic"]["min_rest_hours"] == 16
    assert listed["lead"]["min_rest_hours"] == 8
    assert listed["global"]["source"] == "stored"


def test_explanation_candidates_sorted_by_member_code(cli: Cli) -> None:
    _scenario(cli, ("M-03", "M-01", "M-02"), {"min_count": "2"}, generate=True)
    explanation = _explain(cli)
    first_seat = explanation["seats"][0]
    assert [c["member"] for c in first_seat["candidates"]] == ["M-01", "M-02", "M-03"]
    second_seat = explanation["seats"][1]
    assert second_seat["member_code"] == "M-02"
    results = {c["member"]: c["result"] for c in second_seat["candidates"]}
    assert results == {"M-01": "overlap", "M-02": "assigned", "M-03": "eligible_not_chosen"}


def test_adjacent_availability_windows_do_not_conflict(cli: Cli) -> None:
    _scenario(cli, members=("M-01",), requirement={"start_time": "12:00", "end_time": "18:00"})
    _declare(cli, "M-01", "unavailable", start_time="00:00", end_time="12:00")
    _declare(cli, "M-01", "preferred", start_time="12:00", end_time="18:00")
    plan = _generate(cli)
    assert plan["assignments"][0]["member_code"] == "M-01"
    rows = cli.ok("schedule", "availability-list", "--member", "M-01")
    assert [row["kind"] for row in rows] == ["unavailable", "preferred"]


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
