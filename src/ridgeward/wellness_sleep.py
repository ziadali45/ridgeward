"""Sleep debt: what the check-ins say a member owes their body.

wellness records the daily check-in; this module reads the
sleep column back as debt against a stated nightly need, day
by day over a window, so a short week is visible before it
becomes a fatigue finding. Day boundaries are UTC, stated
once in day_start for the exposure arithmetic that shares them."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from ridgeward import records, validation
from ridgeward.wellness import _parse_day


def day_start(day: date) -> datetime:
    """Midnight at the start of a date, for exact window clipping."""
    return datetime.combine(day, time.min)


def sleep_debt(
    conn: records.Connection,
    *,
    on_date: str | None = None,
    days: int = 7,
    target_minutes: int = 480,
    flag_debt_minutes: int = 600,
) -> dict[str, object]:
    """Cumulative sleep debt per active member over a window.

    Debt sums ``max(0, target - sleep)`` over days the member
    actually checked in: a missing check-in is reported as a
    missing day, never assumed to be zero sleep (that would
    manufacture debt) or full sleep (that would hide it). A
    member is flagged when debt reaches ``flag_debt_minutes``
    (default 10 hours over the window); the report answers
    negative while anyone is flagged.
    """
    span = validation.require_int(days, "days", minimum=1, maximum=90)
    target = validation.require_int(target_minutes, "target_minutes", minimum=60, maximum=960)
    flag_at = validation.require_int(
        flag_debt_minutes, "flag_debt_minutes", minimum=1, maximum=10080
    )
    end = _parse_day(on_date, "on_date")
    start = end - timedelta(days=span - 1)
    rows = conn.execute(
        "SELECT m.code AS member_code, m.name AS member_name, c.on_date, "
        "c.sleep_minutes, c.fatigue, c.illness FROM members m "
        "LEFT JOIN wellness_checkins c ON c.member_id = m.id "
        "AND c.on_date >= ? AND c.on_date <= ? "
        "WHERE m.status = 'active' ORDER BY m.code, c.on_date",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    members_debt: dict[str, dict[str, object]] = {}
    for row in rows:
        entry = members_debt.setdefault(
            str(row["member_code"]),
            {
                "member_code": row["member_code"],
                "member_name": row["member_name"],
                "checkins": 0,
                "sleep_minutes_total": 0,
                "debt_minutes": 0,
                "short_nights": 0,
                "illness_days": 0,
                "worst_sleep_minutes": None,
            },
        )
        if row["on_date"] is None:
            continue
        sleep = int(row["sleep_minutes"])
        entry["checkins"] = int(str(entry["checkins"])) + 1
        entry["sleep_minutes_total"] = int(str(entry["sleep_minutes_total"])) + sleep
        entry["debt_minutes"] = int(str(entry["debt_minutes"])) + max(0, target - sleep)
        entry["short_nights"] = int(str(entry["short_nights"])) + (1 if sleep < target else 0)
        entry["illness_days"] = int(str(entry["illness_days"])) + (1 if row["illness"] else 0)
        worst = entry["worst_sleep_minutes"]
        entry["worst_sleep_minutes"] = min(sleep, int(str(worst))) if worst is not None else sleep
    report_rows: list[dict[str, object]] = []
    for entry in members_debt.values():
        checkins = int(str(entry["checkins"]))
        debt = int(str(entry["debt_minutes"]))
        report_rows.append(
            {
                **entry,
                "missing_days": span - checkins,
                "avg_sleep_minutes_x100": round(
                    100 * int(str(entry["sleep_minutes_total"])) / checkins
                )
                if checkins
                else None,
                "flagged": debt >= flag_at,
            }
        )
    report_rows.sort(key=lambda item: (-int(str(item["debt_minutes"])), str(item["member_code"])))
    return {
        "from_on": start.isoformat(),
        "to_on": end.isoformat(),
        "days": span,
        "target_minutes": target,
        "flag_debt_minutes": flag_at,
        "members": report_rows,
        "flagged_count": sum(1 for row in report_rows if row["flagged"]),
        "members_without_checkins": sum(1 for row in report_rows if row["checkins"] == 0),
    }
