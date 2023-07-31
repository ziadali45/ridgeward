"""Operations analytics: lift downtime, defects, checks, inspections."""

import ops_support as seed
from conftest import Cli


def _lift(cli: Cli, zone_id: int, code: str, capacity: int = 2400) -> int:
    return seed.lift(
        cli, code, zone_id, f"Lift {code}", "chairlift", capacity, 1800, 450, 90, "2015-06-01"
    )


def _hold(cli: Cli, lift_id: int, reason: str, start: str, end: str) -> None:
    op = seed.lift_operation(
        cli, lift_id, 1, start[:11] + "08:00:00", start[:11] + "16:00:00", "closed"
    )
    seed.lift_hold(cli, op, lift_id, start, end, 62, reason)


def test_lift_downtime_pareto_exact(cli: Cli) -> None:
    zone_id, _member_id = seed.base(cli)
    first = _lift(cli, zone_id, "LIFT-01")
    second = _lift(cli, zone_id, "LIFT-02")
    _hold(cli, first, "Wind", "2026-01-10T10:00:00", "2026-01-10T11:00:00")
    _hold(cli, second, "Wind", "2026-01-10T12:00:00", "2026-01-10T12:30:00")
    _hold(cli, first, "Ice", "2026-01-11T09:00:00", "2026-01-11T09:30:00")
    _hold(cli, first, "Mechanical", "2026-01-11T13:00:00", "2026-01-11T13:30:00")
    report = seed.report(
        cli, 1, "ops", "lift-downtime-pareto", "--from-on", "2026-01-10", "--to-on", "2026-01-11"
    )
    assert report == {
        "from_on": "2026-01-10",
        "to_on": "2026-01-11",
        "total_downtime_minutes": 150,
        "reasons": [
            {
                "reason": "Wind",
                "holds": 2,
                "lifts_affected": 2,
                "minutes": 90,
                "share_pct_x100": 6000,
                "cumulative_pct_x100": 6000,
            },
            {
                "reason": "Ice",
                "holds": 1,
                "lifts_affected": 1,
                "minutes": 30,
                "share_pct_x100": 2000,
                "cumulative_pct_x100": 8000,
            },
            {
                "reason": "Mechanical",
                "holds": 1,
                "lifts_affected": 1,
                "minutes": 30,
                "share_pct_x100": 2000,
                "cumulative_pct_x100": 10000,
            },
        ],
        "attention": 1,
    }
    quiet = seed.report(
        cli, 0, "ops", "lift-downtime-pareto", "--from-on", "2026-02-01", "--to-on", "2026-02-28"
    )
    assert quiet["total_downtime_minutes"] == 0
    assert quiet["reasons"] == []
    assert (
        cli.validation_error(
            "ops", "lift-downtime-pareto", "--from-on", "2026-02-02", "--to-on", "2026-02-01"
        )
        == "invalid_interval"
    )


def test_lift_defect_aging_buckets(cli: Cli) -> None:
    zone_id, member_id = seed.base(cli)
    lift_id = _lift(cli, zone_id, "LIFT-01")
    cases = [
        ("DEF-01", "critical", "open", "2026-01-30T09:00:00"),
        ("DEF-02", "high", "in_progress", "2026-01-10T09:00:00"),
        ("DEF-03", "normal", "open", "2025-12-01T09:00:00"),
        ("DEF-04", "low", "resolved", "2025-11-01T09:00:00"),
        ("DEF-05", "low", "open", "2026-02-05T09:00:00"),
    ]
    for code, severity, status, reported in cases:
        seed.lift_defect(
            cli, code, lift_id, f"Defect {code}", severity, status, member_id, reported
        )
    report = seed.report(cli, 1, "ops", "lift-defect-aging", "--as-of", "2026-02-01")
    assert report == {
        "as_of": "2026-02-01",
        "open_defects": 3,
        "buckets": {"0-7": 1, "8-30": 1, "31-90": 1, "91+": 0},
        "by_severity": {"critical": 1, "high": 1, "normal": 1},
        "oldest_age_days": 62,
        "future_dated": 1,
        "attention": 1,
    }


def test_lift_check_reliability_rates(cli: Cli) -> None:
    zone_id, checker = seed.base(cli)
    first = _lift(cli, zone_id, "LIFT-01")
    second = _lift(cli, zone_id, "LIFT-02")
    _lift(cli, zone_id, "LIFT-03")
    for day, result, critical, failed in [
        ("2026-01-10", "pass", 0, 0),
        ("2026-01-11", "pass", 0, 1),
        ("2026-01-12", "pass", 0, 0),
        ("2026-01-13", "fail", 2, 3),
    ]:
        seed.lift_check(cli, first, checker, f"{day}T07:30:00", result, critical, failed)
    for day in ("2026-01-10", "2026-01-11"):
        seed.lift_check(cli, second, checker, f"{day}T07:30:00", "pass", 0, 0)
    report = seed.report(
        cli,
        1,
        "ops",
        "lift-check-reliability",
        "--from-on",
        "2026-01-10",
        "--to-on",
        "2026-01-13",
        attention=1,
    )
    assert seed.values(report, "lifts")[0] == [4, 2, 4, "fail", "LIFT-01", True, 7500, 3]
    assert seed.values(report, "lifts")[1] == [2, 0, 0, "pass", "LIFT-02", False, 10000, 2]
    assert seed.values(report, "lifts")[2] == [0, 0, 0, None, "LIFT-03", False, None, 0]


def test_lift_inspection_forecast_states(cli: Cli) -> None:
    zone_id, inspector = seed.base(cli)
    first = _lift(cli, zone_id, "LIFT-01")
    second = _lift(cli, zone_id, "LIFT-02")
    seed.lift_inspection(cli, first, inspector, "monthly", "2025-12-21", "pass", "2026-01-20")
    seed.lift_inspection(cli, second, inspector, "monthly", "2025-12-11", "pass", "2026-01-10")
    seed.lift_inspection(cli, second, inspector, "annual", "2025-04-01", "pass", "2026-04-01")
    report = seed.report(
        cli, 1, "ops", "lift-inspection-forecast", "--as-of", "2026-01-15", attention=2
    )
    assert seed.values(report, "entries")[0] == [
        -5,
        "monthly",
        "pass",
        "LIFT-02",
        "2026-01-10",
        "overdue",
    ]
    assert seed.values(report, "entries")[1] == [
        5,
        "monthly",
        "pass",
        "LIFT-01",
        "2026-01-20",
        "due_7",
    ]
    assert seed.values(report, "entries")[2] == [
        76,
        "annual",
        "pass",
        "LIFT-02",
        "2026-04-01",
        "due_90",
    ]
    assert seed.values(report, "entries")[3] == [None, "annual", None, "LIFT-01", None, "never"]
    near = seed.report(
        cli, 1, "ops", "lift-inspection-forecast", "--as-of", "2026-01-15", "--within-days", "7"
    )
    assert [e["state"] for e in near["entries"]] == ["overdue", "due_7", "never"]


def test_lift_capacity_exposure_places(cli: Cli) -> None:
    zone_id, _member_id = seed.base(cli)
    lift_id = _lift(cli, zone_id, "LIFT-01", capacity=2400)
    _hold(cli, lift_id, "Wind", "2026-01-10T10:00:00", "2026-01-10T11:00:00")
    report = seed.report(
        cli,
        1,
        "ops",
        "lift-capacity-exposure",
        "--from-on",
        "2026-01-10",
        "--to-on",
        "2026-01-10",
        attention=1,
    )
    assert seed.values(report, "lifts")[0] == [
        2400,
        60,
        "LIFT-01",
        240000,
        1250,
        True,
        1680000,
        480,
        420,
    ]
