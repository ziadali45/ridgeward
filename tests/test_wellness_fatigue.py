"""Fatigue flags, rest compliance, readiness, stand-downs, summary."""

from __future__ import annotations

from conftest import Cli, answer, flags, seed_member, seed_zone

ON = "2026-12-20"


def _ok(cli: Cli, *leaf: str) -> object:
    return cli.ok("wellness", *leaf)


def _err(cli: Cli, *leaf: str, exit_code: int = 1) -> str:
    return cli.error("wellness", *leaf, exit_code=exit_code)


def _ans(cli: Cli, code: int, *leaf: str) -> object:
    return answer(cli, code, "wellness", *leaf)


def _checkin(cli: Cli, member: str, on: str, sleep: str, fatigue: str, **kw: str | bool) -> None:
    args = ["--member", member, "--on-date", on, "--sleep-minutes", sleep]
    args += ["--fatigue", fatigue, "--soreness", kw.get("soreness", "2")]
    if kw.get("illness"):
        args.append("--illness")
    _ok(cli, "checkin", *args)


def _exposure(cli: Cli, member: str, day: str, start: str, end: str) -> None:
    _ok(
        cli,
        "exposure-add",
        *flags(member=member, kind="patrol", started_at=f"{day}T{start}", ended_at=f"{day}T{end}"),
    )


def _scenario(cli: Cli) -> None:
    """M-01 rested, M-02 ill/tired, M-03 over hours, M-04 rest violations."""
    seed_member(cli, certs=())
    seed_member(cli, "M-02", role="patroller", certs=())
    seed_member(cli, "M-03", role="medic", certs=())
    seed_member(cli, "M-04", role="dispatcher", certs=())
    _checkin(cli, "M-01", ON, "480", "1")
    _checkin(cli, "M-02", "2026-12-19", "300", "4", illness=True)
    for day in ("14", "15", "16", "17", "18"):
        _exposure(cli, "M-03", f"2026-12-{day}", "06:00", "16:00")
    for day in ("15", "16", "17", "18", "19", "20"):
        _exposure(cli, "M-04", f"2026-12-{day}", "08:00", "12:00")
    _exposure(cli, "M-04", ON, "20:00", "22:00")


def test_fatigue_flags_with_reasons(cli: Cli) -> None:
    _scenario(cli)
    flagged = _ans(cli, 1, "flags", *flags(on_date=ON))
    assert [row["member_code"] for row in flagged] == ["M-02", "M-03"]
    assert flagged[0]["reasons"] == [
        {"reason": "fatigue_high", "fatigue": 4, "on_date": "2026-12-19"},
        {"reason": "sleep_low", "sleep_minutes": 300, "on_date": "2026-12-19"},
        {"reason": "illness", "on_date": "2026-12-19"},
    ]
    assert flagged[0]["minutes_7d"] == 0
    assert flagged[1]["minutes_7d"] == 3000
    assert flagged[1]["reasons"] == [
        {"reason": "hours_7d_exceeded", "minutes_7d": 3000, "cap_minutes": 2880}
    ]
    # A stricter explicit cap also catches M-04 (1560 trailing minutes).
    strict = _ans(cli, 1, "flags", *flags(on_date=ON, max_hours_7d="20"))
    assert [row["member_code"] for row in strict] == ["M-02", "M-03", "M-04"]
    # Stale check-ins (over two days old) no longer flag on their own.
    later = _ans(cli, 0, "flags", *flags(on_date="2026-12-23"))
    assert later == []


def test_compliance_exact_numbers(cli: Cli) -> None:
    _scenario(cli)
    rows = _ans(cli, 1, "compliance", *flags(on_date=ON))
    by_code = {row["member_code"]: row for row in rows}
    assert by_code["M-01"]["compliant"] is True
    assert by_code["M-01"]["minutes_7d"] == 0
    assert by_code["M-01"]["shortest_rest_gap_minutes"] is None
    over = by_code["M-03"]
    assert over["minutes_7d"] == 3000
    assert over["cap_7d_minutes"] == 2880
    assert over["minutes_28d"] == 3000
    assert over["cap_28d_minutes"] == 11520
    assert over["duty_days_28d"] == 5
    assert over["consecutive_duty_days"] == 5
    assert over["current_streak_days"] == 0
    assert over["shortest_rest_gap_minutes"] == 840
    assert over["min_rest_minutes"] == 720
    assert over["violations"] == [
        {"rule": "max_hours_7d", "measured_minutes": 3000, "limit_minutes": 2880}
    ]
    rest = by_code["M-04"]
    assert rest["minutes_7d"] == 1560
    assert rest["consecutive_duty_days"] == 6
    assert rest["current_streak_days"] == 6
    assert rest["shortest_rest_gap_minutes"] == 480
    assert rest["violations"] == [
        {"rule": "max_consecutive_days", "measured_days": 6, "limit_days": 5},
        {"rule": "min_rest", "measured_minutes": 480, "limit_minutes": 720},
    ]
    only = _ans(cli, 1, "compliance", *flags(on_date=ON, violations_only=True))
    assert [row["member_code"] for row in only] == ["M-03", "M-04"]
    single = _ans(cli, 0, "compliance", *flags(on_date=ON, member="M-01"))
    assert [row["member_code"] for row in single] == ["M-01"]


def test_compliance_counts_shift_assignments(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    cli.ok(
        "shift",
        "add",
        "S-01",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-12-20T08:00",
        "--ends-at",
        "2026-12-20T16:00",
    )
    cli.ok("shift", "assign", "S-01", "M-01", *flags(role="lead"))
    # Overlapping exposure merges with the shift instead of double-counting.
    _exposure(cli, "M-01", ON, "10:00", "18:00")
    rows = _ans(cli, 0, "compliance", *flags(on_date=ON, member="M-01"))
    assert rows[0]["minutes_7d"] == 600
    assert rows[0]["shift_minutes_7d"] == 480
    assert rows[0]["exposure_minutes_7d"] == 480
    assert rows[0]["duty_periods_28d"] == 1
    assert rows[0]["duty_days_28d"] == 1


def test_readiness_levels_and_detail(cli: Cli) -> None:
    _scenario(cli)
    report = _ans(cli, 1, "readiness", *flags(on_date=ON))
    assert report["counts"] == {"green": 1, "amber": 1, "red": 2}
    levels = {row["member_code"]: row["readiness"] for row in report["members"]}
    assert levels == {"M-01": "green", "M-02": "red", "M-03": "red", "M-04": "amber"}
    green = _ans(cli, 0, "readiness-show", "M-01", *flags(on_date=ON))
    assert green["reasons"] == []
    assert green["latest_checkin"]["sleep_minutes"] == 480
    assert green["compliance"]["compliant"] is True
    red = _ans(cli, 1, "readiness-show", "M-02", *flags(on_date=ON))
    assert [reason["reason"] for reason in red["reasons"]] == [
        "illness",
        "fatigue_high",
        "sleep_low",
    ]
    amber = _ans(cli, 0, "readiness-show", "M-04", *flags(on_date=ON))
    assert [reason["reason"] for reason in amber["reasons"]] == [
        "no_checkin",
        "rest_max_consecutive_days",
        "rest_min_rest",
    ]


def test_readiness_stale_and_near_cap_are_amber(cli: Cli) -> None:
    seed_member(cli, certs=())
    seed_member(cli, "M-02", role="patroller", certs=())
    _checkin(cli, "M-01", "2026-12-15", "480", "1")
    _checkin(cli, "M-02", ON, "480", "1")
    for day in ("17", "18", "19", "20"):
        _exposure(cli, "M-02", f"2026-12-{day}", "06:00", "16:30")
    stale = _ans(cli, 0, "readiness-show", "M-01", *flags(on_date=ON))
    assert stale["readiness"] == "amber"
    assert stale["reasons"] == [{"reason": "checkin_stale", "on_date": "2026-12-15", "age_days": 5}]
    near = _ans(cli, 0, "readiness-show", "M-02", *flags(on_date=ON))
    assert near["readiness"] == "amber"
    assert near["reasons"] == [
        {"reason": "hours_7d_near_cap", "minutes_7d": 2520, "cap_minutes": 2880}
    ]


def _standdown(
    cli: Cli,
    code: str = "SD-01",
    member: str = "M-02",
    ordered_by: str = "M-01",
    starts: str = "2026-12-28",
    ends: str = "2026-12-30",
    reason: str = "fatigue",
) -> object:
    return _ok(
        cli,
        "standdown-add",
        code,
        *flags(member=member, ordered_by=ordered_by, starts_on=starts, ends_on=ends, reason=reason),
    )


def _standdown_seed(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    seed_member(cli, "M-02", role="patroller")
    seed_member(cli, "M-05", certs=())


def test_standdown_lifecycle_and_derived_expiry(cli: Cli) -> None:
    _standdown_seed(cli)
    created = _standdown(cli)
    assert created["status"] == "active"
    assert created["days"] == 3
    assert created["member_code"] == "M-02"
    assert created["ordered_by_code"] == "M-01"
    assert created["cleared_by_code"] is None
    past = _standdown(cli, code="SD-02", starts="2026-12-10", ends="2026-12-12", reason="illness")
    assert past["status"] == "expired"
    shown = _ok(cli, "standdown-show", "SD-02", *flags(as_of="2026-12-11"))
    assert shown["status"] == "active"
    active = _ok(cli, "standdown-list", *flags(status="active", as_of=ON))
    assert [row["code"] for row in active] == ["SD-01"]
    expired = _ok(cli, "standdown-list", *flags(status="expired", as_of=ON))
    assert [row["code"] for row in expired] == ["SD-02"]
    by_member = _ok(cli, "standdown-list", *flags(member="M-02", as_of=ON))
    assert [row["code"] for row in by_member] == ["SD-02", "SD-01"]
    covering = _ans(cli, 1, "standdown-active", *flags(on_date="2026-12-29"))
    assert [row["code"] for row in covering] == ["SD-01"]
    assert _ans(cli, 0, "standdown-active", *flags(on_date=ON)) == []
    cleared = _ok(
        cli,
        "standdown-clear",
        "SD-01",
        *flags(cleared_by="M-05", cleared_on="2026-12-29"),
    )
    assert cleared["status"] == "cleared"
    assert cleared["cleared_by_code"] == "M-05"
    assert cleared["cleared_on"] == "2026-12-29"
    audit = cli.ok("audit", "list", *flags(entity="stand_down"))
    assert [entry["action"] for entry in audit] == ["clear", "create", "create"]


def test_standdown_refusals(cli: Cli) -> None:
    _standdown_seed(cli)
    _standdown(cli)

    def add_error(**overrides: str) -> str:
        values = {
            "code": "SD-09",
            "member": "M-02",
            "ordered_by": "M-01",
            "starts_on": "2027-01-05",
            "ends_on": "2027-01-06",
            "reason": "fatigue",
            **overrides,
        }
        code = values.pop("code")
        return _err(cli, "standdown-add", code, *flags(**values))

    assert add_error(starts_on="2026-12-30", ends_on="2027-01-02") == "standdown_overlap"
    assert add_error(ordered_by="M-02") == "standdown_requires_lead"
    assert add_error(code="SD-01") == "duplicate_standdown_code"
    assert (
        _err(
            cli,
            "standdown-add",
            "SD-10",
            *flags(
                member="M-02",
                ordered_by="M-01",
                starts_on="2027-01-06",
                ends_on="2027-01-05",
                reason="fatigue",
            ),
            exit_code=2,
        )
        == "standdown_window_invalid"
    )
    assert _err(cli, "standdown-show", "SD-99") == "standdown_not_found"
    # Clearing: non-lead refused, then a lead succeeds exactly once.
    assert (
        _err(cli, "standdown-clear", "SD-01", *flags(cleared_by="M-02", cleared_on="2026-12-29"))
        == "standdown_requires_lead"
    )
    _ok(cli, "standdown-clear", "SD-01", *flags(cleared_by="M-01", cleared_on="2026-12-29"))
    assert (
        _err(cli, "standdown-clear", "SD-01", *flags(cleared_by="M-01", cleared_on="2026-12-29"))
        == "standdown_not_active"
    )
    # A lead cannot clear their own stand-down.
    _standdown(cli, code="SD-03", member="M-05", starts="2027-01-10", ends="2027-01-11")
    assert (
        _err(cli, "standdown-clear", "SD-03", *flags(cleared_by="M-05", cleared_on="2027-01-10"))
        == "standdown_self_clear"
    )


def test_standdown_blocks_shift_assignment(cli: Cli) -> None:
    _standdown_seed(cli)
    _standdown(cli)
    for code, day in (("S-01", "2026-12-29"), ("S-02", "2026-12-31")):
        cli.ok(
            "shift",
            "add",
            code,
            *flags(zone="T-01", starts_at=f"{day}T08:00", ends_at=f"{day}T16:00"),
        )
    assert (
        cli.error("shift", "assign", "S-01", "M-02", *flags(role="patroller"))
        == "member_stood_down"
    )
    outside = cli.ok("shift", "assign", "S-02", "M-02", *flags(role="patroller"))
    assert outside["status"] == "assigned"
    _ok(cli, "standdown-clear", "SD-01", *flags(cleared_by="M-01", cleared_on="2026-12-28"))
    freed = cli.ok("shift", "assign", "S-01", "M-02", *flags(role="patroller"))
    assert freed["status"] == "assigned"


def test_summary_exact_and_negative(cli: Cli) -> None:
    _scenario(cli)
    _ok(
        cli,
        "standdown-add",
        "SD-01",
        *flags(
            member="M-04",
            ordered_by="M-01",
            starts_on="2026-12-19",
            ends_on="2026-12-21",
            reason="fatigue",
        ),
    )
    summary = _ans(cli, 1, "summary", *flags(on_date=ON))
    assert summary["active_members"] == 4
    assert summary["checked_in"] == 1
    assert summary["avg_sleep_minutes_x100"] == 48000
    assert summary["illness_count"] == 0
    assert summary["checkin_coverage_basis_points"] == 2500
    assert summary["rostered_members"] == 0
    assert summary["rostered_coverage_basis_points"] == 10000
    assert summary["missing_checkins"] == 0
    assert summary["flagged_members"] == 2
    assert summary["active_standdowns"] == 1
    assert summary["exposure_minutes_by_kind"] == {"patrol": 4560}
    assert summary["exposure_total_minutes"] == 4560
    assert summary["compliance_violation_members"] == 2
    assert summary["readiness_counts"] == {"green": 1, "amber": 0, "red": 3}
    assert summary["from_on"] == "2026-11-23"
    assert summary["to_on"] == ON


def test_summary_clean_exits_zero(cli: Cli) -> None:
    seed_member(cli, certs=())
    _checkin(cli, "M-01", ON, "480", "1")
    summary = _ans(cli, 0, "summary", *flags(on_date=ON))
    assert summary["checkin_coverage_basis_points"] == 10000
    assert summary["flagged_members"] == 0
    assert summary["readiness_counts"] == {"green": 1, "amber": 0, "red": 0}
    code, out, _ = cli.run("wellness", "summary", *flags(on_date=ON))
    assert code == 0
    assert "flagged_members" in out


def test_flag_boundaries_do_not_flag(cli: Cli) -> None:
    seed_member(cli, certs=())
    # Fatigue 3 and exactly 360 sleep minutes sit under both thresholds.
    _checkin(cli, "M-01", ON, "360", "3", soreness="5")
    assert _ans(cli, 0, "flags", *flags(on_date=ON)) == []
    detail = _ans(cli, 0, "readiness-show", "M-01", *flags(on_date=ON))
    assert detail["readiness"] == "amber"
    assert detail["reasons"] == [{"reason": "soreness_high", "soreness": 5}]


def test_readiness_red_lines(cli: Cli) -> None:
    seed_member(cli, certs=())
    _checkin(cli, "M-01", ON, "299", "5")
    detail = _ans(cli, 1, "readiness-show", "M-01", *flags(on_date=ON))
    assert detail["readiness"] == "red"
    assert detail["reasons"] == [
        {"reason": "fatigue_red", "fatigue": 5},
        {"reason": "sleep_red", "sleep_minutes": 299},
    ]
    flagged = _ans(cli, 1, "flags", *flags(on_date=ON))
    assert [r["reason"] for r in flagged[0]["reasons"]] == ["fatigue_high", "sleep_low"]


def test_role_rest_rule_override_applies(cli: Cli) -> None:
    seed_member(cli, "M-03", role="medic", certs=())
    cli.ok(
        "schedule",
        "rest-set",
        *flags(role="medic", max_hours_7d="36", max_consecutive_days="3"),
    )
    for day in ("17", "18", "19", "20"):
        _exposure(cli, "M-03", f"2026-12-{day}", "06:00", "16:00")
    rows = _ans(cli, 1, "compliance", *flags(on_date=ON, member="M-03"))
    assert rows[0]["cap_7d_minutes"] == 2160
    assert rows[0]["max_consecutive_days"] == 3
    assert rows[0]["rule_source"] == "stored"
    assert rows[0]["violations"] == [
        {"rule": "max_hours_7d", "measured_minutes": 2400, "limit_minutes": 2160},
        {"rule": "max_consecutive_days", "measured_days": 4, "limit_days": 3},
    ]


def test_candidate_falls_back_to_global_rule(cli: Cli) -> None:
    seed_member(cli, "M-07", role="candidate", certs=())
    rows = _ans(cli, 0, "compliance", *flags(on_date=ON, member="M-07"))
    assert rows[0]["cap_7d_minutes"] == 2880
    assert rows[0]["min_rest_minutes"] == 720
    assert rows[0]["compliant"] is True


def test_summary_rostered_coverage(cli: Cli) -> None:
    seed_member(cli, "M-02", role="patroller")
    seed_zone(cli)
    seed_member(cli)
    cli.ok(
        "shift",
        "add",
        "S-09",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-12-20T09:00",
        "--ends-at",
        "2026-12-20T17:00",
    )
    cli.ok("shift", "assign", "S-09", "M-01", *flags(role="lead"))
    cli.ok("shift", "assign", "S-09", "M-02", *flags(role="patroller"))
    _checkin(cli, "M-01", ON, "480", "1")
    summary = _ans(cli, 1, "summary", *flags(on_date=ON))
    assert summary["rostered_members"] == 2
    assert summary["rostered_checked_in"] == 1
    assert summary["rostered_coverage_basis_points"] == 5000
    assert summary["missing_checkins"] == 1
    assert summary["checked_in"] == 1
    assert summary["checkin_coverage_basis_points"] == 5000


def test_standdown_reason_filter_and_notes(cli: Cli) -> None:
    _standdown_seed(cli)
    noted = cli.ok(
        "wellness",
        "standdown-add",
        "SD-20",
        "--member",
        "M-02",
        "--ordered-by",
        "M-01",
        "--starts-on",
        "2027-02-01",
        "--ends-on",
        "2027-02-03",
        "--reason",
        "injury",
        "--notes",
        "knee review on return",
    )
    assert noted["notes"] == "knee review on return"
    assert noted["reason"] == "injury"
    _standdown(cli, code="SD-21", starts="2027-03-01", ends="2027-03-02", reason="personal")
    injury = _ok(cli, "standdown-list", *flags(reason="injury", as_of="2027-02-02"))
    assert [row["code"] for row in injury] == ["SD-20"]
    personal = _ok(cli, "standdown-list", *flags(reason="personal", as_of="2027-02-02"))
    assert personal[0]["status"] == "active"
    assert personal[0]["days"] == 2
