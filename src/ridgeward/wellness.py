"""Daily wellness check-ins.

A check-in is one member's self-report for one date: sleep in exact
minutes, fatigue and soreness on 1-5 scales, and an illness flag.
Resubmitting the same member and date updates the row (audited as an
update, reported as ``updated``) instead of duplicating it, because a
member correcting a morning report is normal operations.

Field exposure lives in :mod:`ridgeward.exposure`; fatigue, rest, and
readiness reporting in :mod:`ridgeward.fatigue`.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from ridgeward import members, records, timeutil, validation, vocab_wellness
from ridgeward.errors import NotFoundError, ValidationError
from ridgeward.store import Store

_CHECKIN_SELECT = (
    "SELECT c.*, m.code AS member_code, m.name AS member_name "
    "FROM wellness_checkins c JOIN members m ON m.id = c.member_id "
)
_CHECKIN_FIELDS_TEXT = (
    "id member_code member_name on_date sleep_minutes fatigue soreness illness notes"
)
_CHECKIN_FIELDS: tuple[str, ...] = tuple(_CHECKIN_FIELDS_TEXT.split())


def _checkin_dict(row: records.Row) -> dict[str, object]:
    record = records.row_dict(row, _CHECKIN_FIELDS)
    record["illness"] = bool(record["illness"])
    return record


def _parse_day(value: str | None, field: str) -> date:
    if value is None:
        return timeutil.today_utc()
    return timeutil.parse_date(value, field)


def window_dates(
    from_on: str | None, to_on: str | None, *, default_days: int = 28
) -> tuple[date, date]:
    """An inclusive date window; defaults to the trailing ``default_days``."""
    end = _parse_day(to_on, "to")
    start = (
        timeutil.parse_date(from_on, "from") if from_on else end - timedelta(days=default_days - 1)
    )
    if end < start:
        raise ValidationError("--to must not be before --from", code="window_invalid")
    return start, end


def submit_checkin(
    store: Store,
    actor: str,
    *,
    member_code: str,
    on_date: str | None = None,
    sleep_minutes: int,
    fatigue: int,
    soreness: int,
    illness: bool = False,
    notes: str = "",
) -> dict[str, object]:
    day = _parse_day(on_date, "on_date")
    if day > timeutil.today_utc():
        raise ValidationError("on_date must not be in the future", code="date_in_future")
    clean_sleep = validation.require_int(
        sleep_minutes, "sleep_minutes", minimum=0, maximum=vocab_wellness.MAX_SLEEP_MINUTES
    )
    clean_fatigue = validation.require_int(
        fatigue, "fatigue", minimum=vocab_wellness.SCALE_MIN, maximum=vocab_wellness.SCALE_MAX
    )
    clean_soreness = validation.require_int(
        soreness, "soreness", minimum=vocab_wellness.SCALE_MIN, maximum=vocab_wellness.SCALE_MAX
    )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    values = (
        timeutil.format_date(day),
        clean_sleep,
        clean_fatigue,
        clean_soreness,
        1 if illness else 0,
        clean_notes,
    )
    with store.write_transaction():
        member = members.get_member(store.conn, member_code)
        existing = store.conn.execute(
            "SELECT id FROM wellness_checkins WHERE member_id = ? AND on_date = ?",
            (member["id"], values[0]),
        ).fetchone()
        if existing is None:
            store.insert_audited(
                actor,
                "create",
                "wellness_checkin",
                "INSERT INTO wellness_checkins(member_id, on_date, sleep_minutes, fatigue, "
                "soreness, illness, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (member["id"], *values, stamp, stamp),
                {"member": member["code"], "on_date": values[0]},
            )
            action = "created"
        else:
            store.execute_audited(
                actor,
                "update",
                "wellness_checkin",
                int(existing["id"]),
                "UPDATE wellness_checkins SET sleep_minutes = ?, fatigue = ?, soreness = ?, "
                "illness = ?, notes = ?, updated_at = ? WHERE id = ?",
                (*values[1:], stamp, existing["id"]),
                {"member": member["code"], "on_date": values[0]},
            )
            action = "updated"
    result = get_checkin(store.conn, str(member["code"]), on_date=values[0])
    result["action"] = action
    return result


def get_checkin(
    conn: records.Connection, member_code: str, *, on_date: str | None = None
) -> dict[str, object]:
    member = members.get_member(conn, member_code)
    day = _parse_day(on_date, "on_date")
    row = conn.execute(
        _CHECKIN_SELECT + "WHERE c.member_id = ? AND c.on_date = ?",
        (member["id"], timeutil.format_date(day)),
    ).fetchone()
    if row is None:
        raise NotFoundError(
            f"member {member['code']} has no check-in on {day.isoformat()}",
            code="checkin_not_found",
        )
    return _checkin_dict(row)


def latest_checkin(
    conn: records.Connection, member_pk: int, *, on_or_before: date
) -> dict[str, object] | None:
    row = conn.execute(
        _CHECKIN_SELECT + "WHERE c.member_id = ? AND c.on_date <= ? "
        "ORDER BY c.on_date DESC LIMIT 1",
        (member_pk, timeutil.format_date(on_or_before)),
    ).fetchone()
    return _checkin_dict(row) if row is not None else None


def latest_checkins(
    conn: records.Connection, member_pks: list[int], *, on_or_before: date
) -> dict[int, dict[str, object]]:
    """Latest check-in per member in one query, keyed by member id."""
    if not member_pks:
        return {}
    placeholders = ", ".join("?" for _ in member_pks)
    rows = conn.execute(
        _CHECKIN_SELECT
        + f"WHERE c.member_id IN ({placeholders}) AND c.on_date <= ? "
        + "ORDER BY c.member_id, c.on_date DESC",
        (*member_pks, timeutil.format_date(on_or_before)),
    ).fetchall()
    latest: dict[int, dict[str, object]] = {}
    for row in rows:
        member_pk = int(row["member_id"])
        if member_pk not in latest:
            latest[member_pk] = _checkin_dict(row)
    return latest


def list_checkins(
    conn: records.Connection,
    *,
    member_code: str | None = None,
    on_date: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    illness_only: bool = False,
    min_fatigue: int | None = None,
) -> list[dict[str, object]]:
    member_pk = members.member_id(conn, member_code) if member_code else None
    clean_min_fatigue = validation.optional_int(
        min_fatigue,
        "min_fatigue",
        minimum=vocab_wellness.SCALE_MIN,
        maximum=vocab_wellness.SCALE_MAX,
    )
    if on_date:
        start = end = timeutil.parse_date(on_date, "on_date")
    elif from_on or to_on:
        start, end = window_dates(from_on, to_on)
    else:
        start = end = timeutil.today_utc()
    rows = conn.execute(
        _CHECKIN_SELECT + "WHERE (? IS NULL OR c.member_id = ?) "
        "AND c.on_date >= ? AND c.on_date <= ? AND (? = 0 OR c.illness = 1) "
        "AND (? IS NULL OR c.fatigue >= ?) "
        "ORDER BY c.on_date, m.code",
        (
            member_pk,
            member_pk,
            timeutil.format_date(start),
            timeutil.format_date(end),
            1 if illness_only else 0,
            clean_min_fatigue,
            clean_min_fatigue,
        ),
    ).fetchall()
    return [_checkin_dict(row) for row in rows]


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
