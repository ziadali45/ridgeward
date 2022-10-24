"""Patrol scheduling inputs: requirements, availability, rest rules, shared builders."""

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


def _existing_shift(cli: Cli, code: str, starts: str, ends: str, member: str = "M-01") -> None:
    cli.ok("shift", "add", code, *flags(zone="T-01", starts_at=starts, ends_at=ends))
    cli.ok("shift", "assign", code, member, "--role", "patroller")


def test_requirement_crud_and_filters(zone_cli: Cli) -> None:
    seed_zone(zone_cli, "T-02", kind="lift")
    created = _requirement(zone_cli, min_count="2", priority="high", weekdays="fri,thu")
    assert created["weekdays"] == ["thu", "fri"]
    assert created["min_count"] == 2
    assert created["status"] == "active"
    assert created["starts_on"] is None
    _requirement(zone_cli, "R-02", zone="T-02", role="medic", weekdays="sat")
    assert [row["code"] for row in zone_cli.ok("schedule", "requirement-list")] == ["R-01", "R-02"]
    by_zone = zone_cli.ok("schedule", "requirement-list", "--zone", "T-02")
    assert [row["code"] for row in by_zone] == ["R-02"]
    by_role = zone_cli.ok(
        "schedule", "requirement-list", "--role", "patroller", "--priority", "high"
    )
    assert [row["code"] for row in by_role] == ["R-01"]
    shown = zone_cli.ok("schedule", "requirement-show", "R-02")
    assert shown["zone_code"] == "T-02"
    suspended = zone_cli.ok("schedule", "requirement-status", "R-02", "suspended")
    assert suspended["status"] == "suspended"
    active = zone_cli.ok("schedule", "requirement-list", "--status", "active")
    assert [row["code"] for row in active] == ["R-01"]
    assert zone_cli.ok("schedule", "requirement-status", "R-02", "active")["status"] == "active"
    assert (
        zone_cli.error("schedule", "requirement-status", "R-02", "active", exit_code=2)
        == "no_changes"
    )
    assert zone_cli.error("schedule", "requirement-show", "R-99") == "requirement_not_found"
    assert (
        zone_cli.error(
            "schedule", "requirement-add", "R-01", *flags(zone="T-01", role="medic", weekdays="mon")
        )
        == "duplicate_requirement_code"
    )


def test_requirement_validation(zone_cli: Cli) -> None:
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
        error = zone_cli.error(
            "schedule", "requirement-add", f"R-{index:02d}", *flags(**values), exit_code=2
        )
        assert error == expected, overrides
    missing_zone = zone_cli.error(
        "schedule", "requirement-add", "R-99", *flags(zone="T-99", role="medic", weekdays="mon")
    )
    assert missing_zone == "zone_not_found"


def test_availability_declarations_and_conflicts(zone_cli: Cli) -> None:
    _patroller(zone_cli, "M-01")
    morning = _declare(zone_cli, "M-01", "available", start_time="06:00", end_time="12:00")
    assert morning["start_time"] == "06:00"
    afternoon = _declare(zone_cli, "M-01", "preferred", start_time="12:00", end_time="18:00")
    assert afternoon["kind"] == "preferred"
    overlap = zone_cli.error(
        "schedule",
        "availability-add",
        *flags(member="M-01", date=THU, kind="unavailable", start_time="11:00", end_time="13:00"),
    )
    assert overlap == "availability_conflict"
    all_day = zone_cli.error(
        "schedule", "availability-add", *flags(member="M-01", date=THU, kind="unavailable")
    )
    assert all_day == "availability_conflict"
    rows = zone_cli.ok("schedule", "availability-list", "--member", "M-01", "--date", THU)
    assert [row["kind"] for row in rows] == ["available", "preferred"]
    removed = zone_cli.ok("schedule", "availability-remove", str(morning["id"]))
    assert removed == {"id": morning["id"], "member_code": "M-01", "removed": True}
    assert (
        zone_cli.error("schedule", "availability-remove", str(morning["id"]))
        == "availability_not_found"
    )
    incomplete = zone_cli.error(
        "schedule",
        "availability-add",
        *flags(member="M-01", date=FRI, kind="available", start_time="06:00"),
        exit_code=2,
    )
    assert incomplete == "availability_window_incomplete"
    backwards = zone_cli.error(
        "schedule",
        "availability-add",
        *flags(member="M-01", date=FRI, kind="available", start_time="12:00", end_time="06:00"),
        exit_code=2,
    )
    assert backwards == "availability_window_invalid"
    unknown = zone_cli.error(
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


def test_schedule_text_output(zone_cli: Cli) -> None:
    _requirement(zone_cli)
    code, out, _ = zone_cli.run("schedule", "requirement-list")
    assert code == 0
    assert "R-01" in out
    code, out, _ = zone_cli.run("schedule", "rest-list")
    assert code == 0
    assert "global" in out


def test_full_weekday_names_and_notes_stored(zone_cli: Cli) -> None:
    created = _requirement(
        zone_cli, weekdays="Thursday,Monday", notes="holiday cover", priority="critical"
    )
    assert created["weekdays"] == ["mon", "thu"]
    assert created["notes"] == "holiday cover"
    assert created["priority"] == "critical"
    assert created["start_time"] == "08:00"
    assert created["end_time"] == "16:00"


def test_mutations_require_actor(zone_cli: Cli) -> None:
    error = zone_cli.error(
        "schedule",
        "requirement-add",
        "R-01",
        *flags(zone="T-01", role="patroller", weekdays="thu"),
        actor=None,
        exit_code=2,
    )
    assert error == "actor_required"
    code, payload, _ = zone_cli.json("schedule", "rest-list", actor=None)
    assert code == 0
    assert payload[0]["role"] == "global"


def test_requirement_window_sixteen_hour_boundary(zone_cli: Cli) -> None:
    created = _requirement(zone_cli, start_time="00:00", end_time="16:00")
    assert created["end_time"] == "16:00"
    too_long = zone_cli.error(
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


def test_adjacent_availability_windows_do_not_conflict(cli: Cli) -> None:
    _scenario(cli, members=("M-01",), requirement={"start_time": "12:00", "end_time": "18:00"})
    _declare(cli, "M-01", "unavailable", start_time="00:00", end_time="12:00")
    _declare(cli, "M-01", "preferred", start_time="12:00", end_time="18:00")
    plan = _generate(cli)
    assert plan["assignments"][0]["member_code"] == "M-01"
    rows = cli.ok("schedule", "availability-list", "--member", "M-01")
    assert [row["kind"] for row in rows] == ["unavailable", "preferred"]
