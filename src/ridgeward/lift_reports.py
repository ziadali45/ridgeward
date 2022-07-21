"""Lift reports: summary, downtime with availability, wind holds.

Downtime is wind-hold minutes inside closed operating days, exact to
the minute; availability is running minutes over operating minutes
as hundredths of a percent, round-half-up. The summary's attention
count is what makes it exit 1: inspection problems, open critical
defects, lifts that should have been checked today and were not,
and checks that failed today.
"""

from __future__ import annotations

import sqlite3

from ridgeward import lift_checks, lift_inspections, lifts_common, terrain_common
from ridgeward import vocab_lifts as vocab

_MINUTES = (
    "(CAST(strftime('%s', {end}) AS INTEGER) "
    "- CAST(strftime('%s', {start}) AS INTEGER)) / 60"
)


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    on_day = lifts_common.as_of_date(as_of)
    by_status = dict.fromkeys(vocab.LIFT_STATUSES, 0)
    by_status.update(
        terrain_common.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM lifts GROUP BY status"
        )
    )
    by_kind = dict.fromkeys(vocab.LIFT_KINDS, 0)
    by_kind.update(
        terrain_common.grouped_counts(conn, "SELECT kind, COUNT(*) FROM lifts GROUP BY kind")
    )
    due = lift_inspections.inspections_due(conn, as_of=on_day.isoformat())
    inspection_counts = dict.fromkeys(vocab.INSPECTION_STATES, 0)
    for entry in due:
        inspection_counts[str(entry["inspection_state"])] += 1
    inspection_counts["current"] = (
        sum(by_status.values()) - by_status["retired"] - len(due)
    )
    row = conn.execute(
        "SELECT "
        "(SELECT COUNT(*) FROM lift_defects WHERE status IN ('open', 'in_progress')) "
        "AS open_defects, "
        "(SELECT COUNT(*) FROM lift_defects WHERE status IN ('open', 'in_progress') "
        "AND severity = 'critical') AS open_critical_defects, "
        "(SELECT COUNT(*) FROM lift_holds WHERE ended_at IS NULL) AS on_hold_now, "
        "(SELECT COUNT(*) FROM lifts l WHERE l.status IN ('standby', 'operating') "
        "AND (SELECT c.result FROM lift_checks c WHERE c.lift_id = l.id "
        "ORDER BY c.checked_at DESC, c.id DESC LIMIT 1) = 'fail' "
        "AND date((SELECT c.checked_at FROM lift_checks c WHERE c.lift_id = l.id "
        "ORDER BY c.checked_at DESC, c.id DESC LIMIT 1)) = ?) AS checks_failed_today",
        (on_day.isoformat(),),
    ).fetchone()
    not_checked = lift_checks.checks_missing(conn, as_of=on_day.isoformat())
    attention = (
        len(due)
        + int(row["open_critical_defects"])
        + len(not_checked)
        + int(row["checks_failed_today"])
    )
    return {
        "as_of": on_day.isoformat(),
        "lifts_total": sum(by_status.values()),
        "by_status": by_status,
        "by_kind": by_kind,
        "operating_now": by_status["operating"],
        "on_hold_now": int(row["on_hold_now"]),
        "inspection_states": inspection_counts,
        "inspections_due": len(due),
        "open_defects": int(row["open_defects"]),
        "open_critical_defects": int(row["open_critical_defects"]),
        "lifts_not_checked_today": len(not_checked),
        "checks_failed_today": int(row["checks_failed_today"]),
        "attention": attention,
    }


def _period(
    from_on: str | None, to_on: str | None
) -> tuple[str | None, str | None]:
    from_day, to_day = lifts_common.date_range(from_on, to_on)
    return (
        from_day.isoformat() if from_day else None,
        to_day.isoformat() if to_day else None,
    )


def downtime(
    conn: sqlite3.Connection,
    *,
    lift_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    """Per-lift operating, hold, and running minutes over a period."""
    start, end = _period(from_on, to_on)
    lift_pk = None
    if lift_code:
        lift_pk = int(str(lifts_common.get_lift(conn, lift_code)["id"]))
    operation_minutes = _MINUTES.format(start="o.opened_at", end="o.closed_at")
    hold_minutes = _MINUTES.format(start="h.started_at", end="h.ended_at")
    rows = conn.execute(
        "SELECT l.code AS lift_code, l.name, l.status, "
        "(SELECT COUNT(DISTINCT date(o.opened_at)) FROM lift_operations o "
        "WHERE o.lift_id = l.id AND o.status = 'closed' "
        "AND (? IS NULL OR date(o.opened_at) >= ?) "
        "AND (? IS NULL OR date(o.opened_at) <= ?)) AS days_operated, "
        f"(SELECT COALESCE(SUM({operation_minutes}), 0) FROM lift_operations o "
        "WHERE o.lift_id = l.id AND o.status = 'closed' "
        "AND (? IS NULL OR date(o.opened_at) >= ?) "
        "AND (? IS NULL OR date(o.opened_at) <= ?)) AS operating_minutes, "
        f"(SELECT COALESCE(SUM({hold_minutes}), 0) FROM lift_holds h "
        "WHERE h.lift_id = l.id AND h.ended_at IS NOT NULL "
        "AND (? IS NULL OR date(h.started_at) >= ?) "
        "AND (? IS NULL OR date(h.started_at) <= ?)) AS downtime_minutes, "
        "(SELECT COUNT(*) FROM lift_holds h WHERE h.lift_id = l.id "
        "AND h.ended_at IS NOT NULL "
        "AND (? IS NULL OR date(h.started_at) >= ?) "
        "AND (? IS NULL OR date(h.started_at) <= ?)) AS holds, "
        f"(SELECT COALESCE(MAX({hold_minutes}), 0) FROM lift_holds h "
        "WHERE h.lift_id = l.id AND h.ended_at IS NOT NULL "
        "AND (? IS NULL OR date(h.started_at) >= ?) "
        "AND (? IS NULL OR date(h.started_at) <= ?)) AS longest_hold_minutes, "
        "(SELECT COUNT(*) FROM lift_operations o WHERE o.lift_id = l.id "
        "AND o.status = 'open') AS open_operations "
        "FROM lifts l WHERE (? IS NULL OR l.id = ?) ORDER BY l.code",
        (start,) * 2 + (end,) * 2
        + (start,) * 2 + (end,) * 2
        + (start,) * 2 + (end,) * 2
        + (start,) * 2 + (end,) * 2
        + (start,) * 2 + (end,) * 2
        + (lift_pk,) * 2,
    ).fetchall()
    report = []
    for row in rows:
        operating = int(row["operating_minutes"])
        down = int(row["downtime_minutes"])
        running = operating - down
        report.append(
            {
                "lift_code": row["lift_code"],
                "name": row["name"],
                "status": row["status"],
                "from_on": start,
                "to_on": end,
                "days_operated": int(row["days_operated"]),
                "operating_minutes": operating,
                "downtime_minutes": down,
                "running_minutes": running,
                "availability_pct_x100": (
                    lifts_common.ratio_round(running * 10_000, operating)
                    if operating
                    else None
                ),
                "holds": int(row["holds"]),
                "longest_hold_minutes": int(row["longest_hold_minutes"]),
                "open_operations": int(row["open_operations"]),
            }
        )
    return report


def wind_holds(
    conn: sqlite3.Connection,
    *,
    lift_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    """Per-lift wind-hold totals over a period; only lifts held."""
    start, end = _period(from_on, to_on)
    lift_pk = None
    if lift_code:
        lift_pk = int(str(lifts_common.get_lift(conn, lift_code)["id"]))
    hold_minutes = _MINUTES.format(start="h.started_at", end="h.ended_at")
    rows = conn.execute(
        "SELECT l.code AS lift_code, l.wind_limit_kmh, COUNT(*) AS holds, "
        "SUM(CASE WHEN h.ended_at IS NULL THEN 1 ELSE 0 END) AS active_holds, "
        f"COALESCE(SUM(CASE WHEN h.ended_at IS NOT NULL THEN {hold_minutes} "
        "ELSE 0 END), 0) AS hold_minutes, "
        f"COALESCE(MAX(CASE WHEN h.ended_at IS NOT NULL THEN {hold_minutes} "
        "ELSE 0 END), 0) AS longest_hold_minutes, "
        "MAX(h.wind_kmh) AS max_wind_kmh, "
        "SUM(CASE WHEN h.wind_kmh >= l.wind_limit_kmh THEN 1 ELSE 0 END) "
        "AS over_limit_holds "
        "FROM lift_holds h JOIN lifts l ON l.id = h.lift_id "
        "WHERE (? IS NULL OR h.lift_id = ?) "
        "AND (? IS NULL OR date(h.started_at) >= ?) "
        "AND (? IS NULL OR date(h.started_at) <= ?) "
        "GROUP BY l.id ORDER BY hold_minutes DESC, l.code",
        (lift_pk,) * 2 + (start,) * 2 + (end,) * 2,
    ).fetchall()
    return [
        {
            "lift_code": row["lift_code"],
            "wind_limit_kmh": int(row["wind_limit_kmh"]),
            "from_on": start,
            "to_on": end,
            "holds": int(row["holds"]),
            "active_holds": int(row["active_holds"]),
            "hold_minutes": int(row["hold_minutes"]),
            "longest_hold_minutes": int(row["longest_hold_minutes"]),
            "max_wind_kmh": row["max_wind_kmh"],
            "over_limit_holds": int(row["over_limit_holds"]),
        }
        for row in rows
    ]
