"""Wellness check-in trends and missing check-ins.

Trends read a member's recent check-ins as exact sleep, fatigue,
and soreness figures; missing lists who has not reported for a
date. Check-in submission and listing stay in wellness."""

from __future__ import annotations

from datetime import timedelta

from ridgeward import members, records, timeutil, vocab_wellness
from ridgeward.wellness import _CHECKIN_SELECT, _checkin_dict, _parse_day, window_dates


def checkin_history(
    conn: records.Connection,
    member_code: str,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    member = members.get_member(conn, member_code)
    start, end = window_dates(from_on, to_on)
    rows = conn.execute(
        _CHECKIN_SELECT + "WHERE c.member_id = ? AND c.on_date >= ? AND c.on_date <= ? "
        "ORDER BY c.on_date",
        (member["id"], timeutil.format_date(start), timeutil.format_date(end)),
    ).fetchall()
    return [_checkin_dict(row) for row in rows]


def checkin_trends(
    conn: records.Connection,
    member_code: str,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Exact averages over a window, as integer hundredths to stay exact."""
    member = members.get_member(conn, member_code)
    start, end = window_dates(from_on, to_on)
    rows = checkin_history(
        conn, str(member["code"]), from_on=start.isoformat(), to_on=end.isoformat()
    )
    count = len(rows)
    window_days = (end - start).days + 1

    present = {timeutil.parse_stored_date(str(row["on_date"])) for row in rows}
    longest_streak = 0
    streak = 0
    day = start
    while day <= end:
        streak = streak + 1 if day in present else 0
        longest_streak = max(longest_streak, streak)
        day += timedelta(days=1)
    trailing_streak = 0
    day = end
    while day in present:
        trailing_streak += 1
        day -= timedelta(days=1)

    def hundredths(field: str) -> int | None:
        if not count:
            return None
        return sum(int(str(row[field])) for row in rows) * 100 // count

    return {
        "member_code": member["code"],
        "from_on": start.isoformat(),
        "to_on": end.isoformat(),
        "window_days": window_days,
        "checkins": count,
        "coverage_basis_points": count * 10000 // window_days,
        "missing_days": window_days - count,
        "longest_streak_days": longest_streak,
        "trailing_streak_days": trailing_streak,
        "avg_sleep_minutes_x100": hundredths("sleep_minutes"),
        "avg_fatigue_x100": hundredths("fatigue"),
        "avg_soreness_x100": hundredths("soreness"),
        "min_sleep_minutes": min((int(str(r["sleep_minutes"])) for r in rows), default=None),
        "illness_days": sum(1 for row in rows if row["illness"]),
        "high_fatigue_days": sum(
            1 for row in rows if int(str(row["fatigue"])) >= vocab_wellness.FATIGUE_FLAG_LEVEL
        ),
        "low_sleep_days": sum(
            1 for row in rows if int(str(row["sleep_minutes"])) < vocab_wellness.SLEEP_FLAG_MINUTES
        ),
    }


def missing_checkins(
    conn: records.Connection, *, on_date: str | None = None
) -> list[dict[str, object]]:
    """Members rostered on a date (shift starting that day) with no check-in."""
    day = _parse_day(on_date, "on_date")
    rows = conn.execute(
        "SELECT m.code AS member_code, m.name AS member_name, "
        "GROUP_CONCAT(s.code, ',') AS shift_codes FROM assignments a "
        "JOIN shifts s ON s.id = a.shift_id JOIN members m ON m.id = a.member_id "
        "WHERE a.status IN ('assigned', 'confirmed', 'completed') "
        "AND s.status != 'cancelled' AND date(s.starts_at) = ? "
        "AND NOT EXISTS (SELECT 1 FROM wellness_checkins c "
        "WHERE c.member_id = m.id AND c.on_date = ?) "
        "GROUP BY m.id ORDER BY m.code",
        (day.isoformat(), day.isoformat()),
    ).fetchall()
    return [
        {
            "member_code": row["member_code"],
            "member_name": row["member_name"],
            "on_date": day.isoformat(),
            "shift_codes": str(row["shift_codes"]).split(","),
        }
        for row in rows
    ]
