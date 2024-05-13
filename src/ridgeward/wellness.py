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

from datetime import date, timedelta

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
            store.insert_stamped(
                actor,
                "create",
                "wellness_checkin",
                "INSERT INTO wellness_checkins(member_id, on_date, sleep_minutes, fatigue, "
                "soreness, illness, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (member["id"], *values),
                {"member": member["code"], "on_date": values[0]},
                stamp=stamp,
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
