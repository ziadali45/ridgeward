"""Wellness trends and missing-check-in reporting."""

from conftest import Cli, flags, seed_member, seed_zone
from test_wellness_checkins import _ans, _checkin, _ok, _window


def _roster(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    seed_member(cli, "M-02", role="patroller")
    cli.ok(
        "shift",
        "add",
        "S-01",
        *flags(zone="T-01", starts_at="2026-12-20T08:00", ends_at="2026-12-20T16:00"),
    )
    cli.ok("shift", "assign", "S-01", "M-01", *flags(role="lead"))
    cli.ok("shift", "assign", "S-01", "M-02", *flags(role="patroller"))


def test_trends_exact_hundredths(cli: Cli) -> None:
    seed_member(cli, certs=())
    _checkin(cli, on="2026-12-01", sleep="480", fatigue="2", soreness="1")
    _checkin(cli, on="2026-12-02", sleep="360", fatigue="4", soreness="3", illness=True)
    _checkin(cli, on="2026-12-04", sleep="300", fatigue="5", soreness="5")
    trends = _ok(cli, "checkin-trends", "M-01", *_window("2026-12-01", "2026-12-04"))
    assert trends == {
        "member_code": "M-01",
        "from_on": "2026-12-01",
        "to_on": "2026-12-04",
        "window_days": 4,
        "checkins": 3,
        "coverage_basis_points": 7500,
        "missing_days": 1,
        "longest_streak_days": 2,
        "trailing_streak_days": 1,
        "avg_sleep_minutes_x100": 38000,
        "avg_fatigue_x100": 366,
        "avg_soreness_x100": 300,
        "min_sleep_minutes": 300,
        "illness_days": 1,
        "high_fatigue_days": 2,
        "low_sleep_days": 1,
    }
    empty = _ok(cli, "checkin-trends", "M-01", *_window("2026-11-01", "2026-11-07"))
    assert empty["checkins"] == 0
    assert empty["avg_sleep_minutes_x100"] is None
    assert empty["min_sleep_minutes"] is None
    assert empty["coverage_basis_points"] == 0


def test_missing_checkins_report(cli: Cli) -> None:
    _roster(cli)
    _checkin(cli)
    missing = _ans(cli, 1, "checkin-missing", *flags(on_date="2026-12-20"))
    assert missing == [
        {
            "member_code": "M-02",
            "member_name": "Member M-02",
            "on_date": "2026-12-20",
            "shift_codes": ["S-01"],
        }
    ]
    _checkin(cli, member="M-02")
    assert _ans(cli, 0, "checkin-missing", *flags(on_date="2026-12-20")) == []
    # A date nobody is rostered has nobody missing.
    assert _ans(cli, 0, "checkin-missing", *flags(on_date="2026-12-21")) == []


def test_missing_ignores_declined_and_cancelled(cli: Cli) -> None:
    _roster(cli)
    cli.ok("shift", "assignment-status", "S-01", "M-02", "declined")
    assert _ans(cli, 1, "checkin-missing", *flags(on_date="2026-12-20")) == [
        {
            "member_code": "M-01",
            "member_name": "Member M-01",
            "on_date": "2026-12-20",
            "shift_codes": ["S-01"],
        }
    ]
    cli.ok("shift", "status", "S-01", "cancelled")
    assert _ans(cli, 0, "checkin-missing", *flags(on_date="2026-12-20")) == []


def test_missing_groups_multiple_shifts(cli: Cli) -> None:
    _roster(cli)
    cli.ok(
        "shift",
        "add",
        "S-02",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-12-20T18:00",
        "--ends-at",
        "2026-12-20T22:00",
    )
    cli.ok("shift", "assign", "S-02", "M-02", *flags(role="patroller"))
    missing = _ans(cli, 1, "checkin-missing", *flags(on_date="2026-12-20"))
    by_code = {row["member_code"]: row["shift_codes"] for row in missing}
    assert by_code == {"M-01": ["S-01"], "M-02": ["S-01", "S-02"]}


def test_trends_default_window_is_28_days(cli: Cli) -> None:
    seed_member(cli, certs=())
    _checkin(cli, on="2026-12-20", sleep="420", fatigue="2", soreness="2")
    trends = _ok(cli, "checkin-trends", "M-01", "--to", "2026-12-20")
    assert trends["from_on"] == "2026-11-23"
    assert trends["window_days"] == 28
    assert trends["checkins"] == 1
    assert trends["coverage_basis_points"] == 357
    assert trends["avg_sleep_minutes_x100"] == 42000
