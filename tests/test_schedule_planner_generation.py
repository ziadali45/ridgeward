"""Schedule planner generation: preference, fairness, priority, and coverage shape."""

import test_schedule_inputs as inputs
from conftest import Cli, seed_member, seed_zone


def test_generate_prefers_preferred_declaration(cli: Cli) -> None:
    inputs._scenario(cli, ("M-01", "M-02"))
    inputs._declare(cli, "M-02", "preferred", start_time="08:00", end_time="16:00")
    plan = inputs._generate(cli)
    assert plan["filled"] == 1
    assert plan["assignments"][0]["member_code"] == "M-02"
    explanation = inputs._explain(cli)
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
    plan = inputs._scenario(
        cli, ("M-01", "M-02"), {"weekdays": "thu,fri"}, generate=True, ends=inputs.FRI
    )
    assert [row["member_code"] for row in plan["assignments"]] == ["M-01", "M-02"]
    fairness = cli.ok("schedule", "plan-fairness", "P-01")
    assert fairness["members_assigned"] == 2
    assert fairness["total_minutes"] == 960
    assert fairness["spread_minutes"] == 0
    assert fairness["mean_minutes"] == 480.0
    assert fairness["members"][0]["roles"] == {"patroller": 1}
    assert fairness["members"][0]["hours"] == 8.0


def test_priority_wins_competing_seats(zone_cli: Cli) -> None:
    seed_member(zone_cli, "M-01", role="lead")
    inputs._requirement(zone_cli, "R-LOW", role="patroller", priority="low")
    inputs._requirement(zone_cli, "R-CRIT", role="lead", priority="critical")
    plan = inputs._generate(zone_cli)
    by_requirement = {row["requirement_code"]: row for row in plan["assignments"]}
    assert by_requirement["R-CRIT"]["member_code"] == "M-01"
    assert by_requirement["R-LOW"]["status"] == "unfilled"
    seat = inputs._explain(zone_cli, requirement="R-LOW")["seats"][0]
    assert seat["rejection_counts"]["overlap"] == 1
    gaps = zone_cli.json("schedule", "plan-gaps", "P-01")[1]
    assert [gap["requirement_code"] for gap in gaps] == ["R-LOW"]


def test_min_count_seats_and_shortfall(zone_cli: Cli) -> None:
    inputs._patroller(zone_cli, "M-01")
    inputs._patroller(zone_cli, "M-02")
    inputs._requirement(zone_cli, min_count="3")
    plan = inputs._generate(zone_cli)
    assert plan["slots"] == 3
    assert plan["filled"] == 2
    assert [row["member_code"] for row in plan["assignments"]] == ["M-01", "M-02", None]
    seat_three = inputs._explain(zone_cli)["seats"][2]
    assert seat_three["rejection_counts"]["overlap"] == 2


def test_rostered_minutes_break_fairness_tie(zone_cli: Cli) -> None:
    inputs._patroller(zone_cli, "M-01")
    inputs._patroller(zone_cli, "M-02")
    inputs._requirement(zone_cli, weekdays="fri")
    inputs._existing_shift(zone_cli, "S-01", f"{inputs.THU}T08:00", f"{inputs.THU}T16:00")
    plan = inputs._generate(zone_cli, ends=inputs.FRI)
    assert plan["assignments"][0]["member_code"] == "M-02"


def test_generation_is_deterministic(zone_cli: Cli) -> None:
    inputs._patroller(zone_cli, "M-01")
    inputs._patroller(zone_cli, "M-02")
    inputs._requirement(zone_cli, weekdays="thu,fri", min_count="2")
    first = inputs._generate(zone_cli, code="P-01", ends=inputs.FRI)
    second = inputs._generate(zone_cli, code="P-02", ends=inputs.FRI)
    first_members = [row["member_code"] for row in first["assignments"]]
    second_members = [row["member_code"] for row in second["assignments"]]
    assert first_members == second_members == ["M-01", "M-02", "M-01", "M-02"]


def test_coverage_groups_by_zone_and_role(zone_cli: Cli) -> None:
    seed_zone(zone_cli, "T-02", kind="lift")
    inputs._patroller(zone_cli, "M-01")
    seed_member(zone_cli, "M-02", role="medic", certs=("first_aid", "advanced_medical"))
    inputs._requirement(zone_cli, "R-01")
    inputs._requirement(
        zone_cli, "R-02", zone="T-02", role="medic", start_time="09:00", end_time="17:00"
    )
    inputs._generate(zone_cli)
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


def test_all_day_preferred_and_covering_available(cli: Cli) -> None:
    inputs._scenario(cli, ("M-01", "M-02"))
    inputs._declare(cli, "M-01", "available", start_time="07:00", end_time="17:00")
    inputs._declare(cli, "M-02", "preferred")
    plan = inputs._generate(cli)
    assert plan["assignments"][0]["member_code"] == "M-02"
    rows = cli.ok("schedule", "availability-list", "--kind", "preferred")
    assert [row["member_code"] for row in rows] == ["M-02"]
    assert rows[0]["start_time"] is None


def test_same_time_requirements_take_zone_order(zone_cli: Cli) -> None:
    seed_zone(zone_cli, "T-02", kind="bowl")
    inputs._patroller(zone_cli, "M-01")
    inputs._requirement(zone_cli, "R-02", zone="T-02")
    inputs._requirement(zone_cli, "R-01", zone="T-01")
    plan = inputs._generate(zone_cli)
    by_requirement = {row["requirement_code"]: row["status"] for row in plan["assignments"]}
    assert by_requirement == {"R-01": "filled", "R-02": "unfilled"}


def test_gaps_sorted_by_priority(zone_cli: Cli) -> None:
    inputs._requirement(zone_cli, "R-LOW", priority="low")
    inputs._requirement(zone_cli, "R-CRIT", priority="critical")
    inputs._requirement(zone_cli, "R-MID", priority="normal")
    plan = inputs._generate(zone_cli)
    assert plan["unfilled"] == 3
    gaps = zone_cli.json("schedule", "plan-gaps", "P-01")[1]
    assert [gap["requirement_code"] for gap in gaps] == ["R-CRIT", "R-MID", "R-LOW"]
    assert all(gap["rejection_counts"]["unavailable"] == 0 for gap in gaps)


def test_fairness_spread_with_uneven_windows(zone_cli: Cli) -> None:
    inputs._patroller(zone_cli, "M-01")
    inputs._patroller(zone_cli, "M-02")
    inputs._requirement(zone_cli, "R-01", end_time="12:00")
    inputs._requirement(zone_cli, "R-02", start_time="12:00", end_time="20:00")
    zone_cli.ok("schedule", "rest-set", "--min-rest-hours", "0")
    plan = inputs._generate(zone_cli)
    assert plan["filled"] == 2
    fairness = zone_cli.ok("schedule", "plan-fairness", "P-01")
    assert fairness["min_minutes"] == 240
    assert fairness["max_minutes"] == 480
    assert fairness["spread_minutes"] == 240
    assert fairness["spread_hours"] == 4.0


def test_partial_coverage_percentage(cli: Cli) -> None:
    inputs._scenario(cli, requirement={"min_count": "2"}, generate=True)
    coverage = cli.json("schedule", "plan-coverage", "P-01")[1]
    assert coverage[0]["fill_pct"] == 50.0
    assert coverage[0]["required"] == 2
    assert coverage[0]["filled"] == 1


def test_weekend_requirement_over_two_weeks(cli: Cli) -> None:
    plan = inputs._scenario(
        cli,
        ("M-01", "M-02"),
        {"weekdays": "sat,sun"},
        generate=True,
        ends="2027-01-03",
    )
    dates = [row["on_date"] for row in plan["assignments"]]
    assert dates == ["2026-12-26", "2026-12-27", "2027-01-02", "2027-01-03"]
    assert [row["member_code"] for row in plan["assignments"]] == ["M-01", "M-02", "M-01", "M-02"]
