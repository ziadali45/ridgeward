"""One-screen wellness summary for a lead starting a shift.

``readiness`` levels each member green, amber, or red; this
module aggregates the whole roster beside them -- check-in
coverage, fatigue flags, active stand-downs, exposure minutes
by kind, and compliance violations over the stated window.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import (
    exposure_reports,
    fatigue,
    fatigue_flags,
    records,
    standdowns,
    wellness,
    wellness_trends,
)
from ridgeward.errors import ValidationError
from ridgeward.readiness import readiness_report


def wellness_summary(
    conn: records.Connection, *, on_date: str | None = None, from_on: str | None = None,
    to_on: str | None = None
) -> dict[str, object]:
    """One-screen state: coverage, flags, stand-downs, exposure, violations."""
    on = fatigue.report_day(on_date)
    start, end = (
        wellness.window_dates(from_on, to_on)
        if (from_on or to_on)
        else (
            on - timedelta(days=27),
            on,
        )
    )
    if end < start:
        raise ValidationError("--to must not be before --from", code="window_invalid")
    rostered = conn.execute(
        "SELECT COUNT(DISTINCT a.member_id) AS n FROM assignments a "
        "JOIN shifts s ON s.id = a.shift_id "
        "WHERE a.status IN ('assigned', 'confirmed', 'completed') "
        "AND s.status != 'cancelled' AND date(s.starts_at) = ?",
        (on.isoformat(),),
    ).fetchone()
    missing = wellness_trends.missing_checkins(conn, on_date=on.isoformat())
    rostered_count = int(rostered["n"])
    covered = rostered_count - len(missing)
    active_count = len(fatigue.active_members(conn))
    checked_in = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(sleep_minutes), 0) AS sleep_total, "
        "COALESCE(SUM(illness), 0) AS illness_total "
        "FROM wellness_checkins WHERE on_date = ?",
        (on.isoformat(),),
    ).fetchone()
    by_kind: dict[str, int] = {}
    for entry in exposure_reports.exposure_totals(
        conn, from_on=start.isoformat(), to_on=end.isoformat()
    ):
        for kind, minutes in records.int_dict(entry["by_kind"], "exposure by_kind").items():
            by_kind[kind] = by_kind.get(kind, 0) + minutes
    violations = fatigue_flags.compliance_report(conn, on_date=on.isoformat(), violations_only=True)
    readiness = readiness_report(conn, on_date=on.isoformat())
    return {
        "on_date": on.isoformat(),
        "from_on": start.isoformat(),
        "to_on": end.isoformat(),
        "active_members": active_count,
        "checked_in": int(checked_in["n"]),
        "avg_sleep_minutes_x100": (
            int(checked_in["sleep_total"]) * 100 // int(checked_in["n"])
            if int(checked_in["n"])
            else None
        ),
        "illness_count": int(checked_in["illness_total"]),
        "checkin_coverage_basis_points": (
            int(checked_in["n"]) * 10000 // active_count if active_count else 0
        ),
        "rostered_members": rostered_count,
        "rostered_checked_in": covered,
        "rostered_coverage_basis_points": (
            covered * 10000 // rostered_count if rostered_count else 10000
        ),
        "missing_checkins": len(missing),
        "flagged_members": len(fatigue_flags.fatigue_flags(conn, on_date=on.isoformat())),
        "active_standdowns": len(standdowns.active_on(conn, on_date=on.isoformat())),
        "exposure_minutes_by_kind": by_kind,
        "exposure_total_minutes": sum(by_kind.values()),
        "compliance_violation_members": len(violations),
        "readiness_counts": readiness["counts"],
    }
