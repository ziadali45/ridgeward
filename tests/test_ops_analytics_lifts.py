"""Operations analytics: lift downtime, defects, checks, inspections."""

import ops_support as seed
from conftest import Cli, answer


def _lift(cli: Cli, zone_id: int, code: str, capacity: int = 2400) -> int:
    return seed.put(
        cli,
        "lifts",
        code=code,
        zone_id=zone_id,
        name=f"Lift {code}",
        kind="chairlift",
        capacity_per_hour=capacity,
        length_m=1800,
        vertical_m=450,
        carriers=90,
        installed_on="2015-06-01",
    )


def _hold(cli: Cli, lift_id: int, reason: str, start: str, end: str) -> None:
    op = seed.put(
        cli,
        "lift_operations",
        lift_id=lift_id,
        operator_id=1,
        opened_at=start[:11] + "08:00:00",
        closed_at=start[:11] + "16:00:00",
        status="closed",
    )
    seed.put(
        cli,
        "lift_holds",
        operation_id=op,
        lift_id=lift_id,
        started_at=start,
        ended_at=end,
        wind_kmh=62,
        reason=reason,
    )


def test_lift_downtime_pareto_exact(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    seed.member(cli)
    first = _lift(cli, zone_id, "LIFT-01")
    second = _lift(cli, zone_id, "LIFT-02")
    _hold(cli, first, "Wind", "2026-01-10T10:00:00", "2026-01-10T11:00:00")
    _hold(cli, second, "Wind", "2026-01-10T12:00:00", "2026-01-10T12:30:00")
    _hold(cli, first, "Ice", "2026-01-11T09:00:00", "2026-01-11T09:30:00")
    _hold(cli, first, "Mechanical", "2026-01-11T13:00:00", "2026-01-11T13:30:00")
    report = answer(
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
    quiet = answer(
        cli, 0, "ops", "lift-downtime-pareto", "--from-on", "2026-02-01", "--to-on", "2026-02-28"
    )
    assert isinstance(quiet, dict)
    assert quiet["total_downtime_minutes"] == 0
    assert quiet["reasons"] == []
    assert (
        cli.validation_error(
            "ops", "lift-downtime-pareto", "--from-on", "2026-02-02", "--to-on", "2026-02-01"
        )
        == "invalid_interval"
    )


def test_lift_defect_aging_buckets(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    member_id = seed.member(cli)
    lift_id = _lift(cli, zone_id, "LIFT-01")
    cases = [
        ("DEF-01", "critical", "open", "2026-01-30T09:00:00"),
        ("DEF-02", "high", "in_progress", "2026-01-10T09:00:00"),
        ("DEF-03", "normal", "open", "2025-12-01T09:00:00"),
        ("DEF-04", "low", "resolved", "2025-11-01T09:00:00"),
        ("DEF-05", "low", "open", "2026-02-05T09:00:00"),
    ]
    for code, severity, status, reported in cases:
        seed.put(
            cli,
            "lift_defects",
            code=code,
            lift_id=lift_id,
            title=f"Defect {code}",
            severity=severity,
            status=status,
            reported_by_id=member_id,
            reported_at=reported,
        )
    report = answer(cli, 1, "ops", "lift-defect-aging", "--as-of", "2026-02-01")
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
    zone_id = seed.zone(cli)
    checker = seed.member(cli)
    first = _lift(cli, zone_id, "LIFT-01")
    second = _lift(cli, zone_id, "LIFT-02")
    _lift(cli, zone_id, "LIFT-03")
    for day, result, critical, failed in [
        ("2026-01-10", "pass", 0, 0),
        ("2026-01-11", "pass", 0, 1),
        ("2026-01-12", "pass", 0, 0),
        ("2026-01-13", "fail", 2, 3),
    ]:
        seed.put(
            cli,
            "lift_checks",
            lift_id=first,
            checker_id=checker,
            checked_at=f"{day}T07:30:00",
            result=result,
            critical_failures=critical,
            failed_items=failed,
        )
    for day in ("2026-01-10", "2026-01-11"):
        seed.put(
            cli,
            "lift_checks",
            lift_id=second,
            checker_id=checker,
            checked_at=f"{day}T07:30:00",
            result="pass",
            critical_failures=0,
            failed_items=0,
        )
    report = answer(
        cli, 1, "ops", "lift-check-reliability", "--from-on", "2026-01-10", "--to-on", "2026-01-13"
    )
    assert isinstance(report, dict)
    assert report["lifts"] == [
        {
            "lift_code": "LIFT-01",
            "checks": 4,
            "passes": 3,
            "pass_rate_pct_x100": 7500,
            "critical_failures": 2,
            "failed_items": 4,
            "last_result": "fail",
            "needs_attention": True,
        },
        {
            "lift_code": "LIFT-02",
            "checks": 2,
            "passes": 2,
            "pass_rate_pct_x100": 10000,
            "critical_failures": 0,
            "failed_items": 0,
            "last_result": "pass",
            "needs_attention": False,
        },
        {
            "lift_code": "LIFT-03",
            "checks": 0,
            "passes": 0,
            "pass_rate_pct_x100": None,
            "critical_failures": 0,
            "failed_items": 0,
            "last_result": None,
            "needs_attention": False,
        },
    ]
    assert report["attention"] == 1


def test_lift_inspection_forecast_states(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    inspector = seed.member(cli)
    first = _lift(cli, zone_id, "LIFT-01")
    second = _lift(cli, zone_id, "LIFT-02")
    seed.put(
        cli,
        "lift_inspections",
        lift_id=first,
        inspector_id=inspector,
        kind="monthly",
        inspected_on="2025-12-21",
        result="pass",
        next_due_on="2026-01-20",
    )
    seed.put(
        cli,
        "lift_inspections",
        lift_id=second,
        inspector_id=inspector,
        kind="monthly",
        inspected_on="2025-12-11",
        result="pass",
        next_due_on="2026-01-10",
    )
    seed.put(
        cli,
        "lift_inspections",
        lift_id=second,
        inspector_id=inspector,
        kind="annual",
        inspected_on="2025-04-01",
        result="pass",
        next_due_on="2026-04-01",
    )
    report = answer(cli, 1, "ops", "lift-inspection-forecast", "--as-of", "2026-01-15")
    assert isinstance(report, dict)
    assert report["entries"] == [
        {
            "lift_code": "LIFT-02",
            "kind": "monthly",
            "state": "overdue",
            "next_due_on": "2026-01-10",
            "days_until_due": -5,
            "last_result": "pass",
        },
        {
            "lift_code": "LIFT-01",
            "kind": "monthly",
            "state": "due_7",
            "next_due_on": "2026-01-20",
            "days_until_due": 5,
            "last_result": "pass",
        },
        {
            "lift_code": "LIFT-02",
            "kind": "annual",
            "state": "due_90",
            "next_due_on": "2026-04-01",
            "days_until_due": 76,
            "last_result": "pass",
        },
        {
            "lift_code": "LIFT-01",
            "kind": "annual",
            "state": "never",
            "next_due_on": None,
            "days_until_due": None,
            "last_result": None,
        },
    ]
    assert report["attention"] == 2
    near = answer(
        cli, 1, "ops", "lift-inspection-forecast", "--as-of", "2026-01-15", "--within-days", "7"
    )
    assert isinstance(near, dict)
    assert [e["state"] for e in near["entries"]] == ["overdue", "due_7", "never"]


def test_lift_capacity_exposure_places(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    seed.member(cli)
    lift_id = _lift(cli, zone_id, "LIFT-01", capacity=2400)
    _hold(cli, lift_id, "Wind", "2026-01-10T10:00:00", "2026-01-10T11:00:00")
    report = answer(
        cli, 1, "ops", "lift-capacity-exposure", "--from-on", "2026-01-10", "--to-on", "2026-01-10"
    )
    assert isinstance(report, dict)
    assert report["lifts"] == [
        {
            "lift_code": "LIFT-01",
            "capacity_per_hour": 2400,
            "operating_minutes": 480,
            "running_minutes": 420,
            "hold_minutes": 60,
            "offered_places_x100": 1680000,
            "lost_places_x100": 240000,
            "lost_share_pct_x100": 1250,
            "needs_attention": True,
        }
    ]
    assert report["attention"] == 1
