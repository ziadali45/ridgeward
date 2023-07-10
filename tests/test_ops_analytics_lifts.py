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
