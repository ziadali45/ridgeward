"""K9 training sessions and the weekly minutes target.

Training is logged per session and judged weekly: every non-retired
dog owes the target minutes in each ISO week, and the weekly report
names the dogs below it, including dogs with no sessions at all.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import k9_common, members, records, timeutil, validation, vocab_k9
from ridgeward.errors import ValidationError
from ridgeward.store import Store

_TRAINING_SELECT = (
    "SELECT t.*, d.code AS dog_code, h.code AS handler_code "
    "FROM k9_training_sessions t JOIN k9_dogs d ON d.id = t.dog_id "
    "JOIN members h ON h.id = t.handler_id "
)
_TRAINING_FIELDS = (
    "id",
    "dog_code",
    "handler_code",
    "on_date",
    "kind",
    "duration_minutes",
    "result",
    "notes",
)


def add_training(
    store: Store,
    actor: str,
    *,
    dog_code: str,
    handler_code: str,
    on_date: str,
    kind: str,
    duration_minutes: int,
    result: str,
    notes: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab_k9.TRAINING_KINDS)
    clean_result = validation.require_choice(result, "result", vocab_k9.TRAINING_RESULTS)
    minutes = validation.require_int(
        duration_minutes, "duration_minutes", minimum=1, maximum=vocab_k9.MAX_TRAINING_MINUTES
    )
    when = timeutil.parse_date(on_date, "on_date")
    if when > timeutil.today_utc():
        raise ValidationError("on_date must not be in the future", code="date_in_future")
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        dog = k9_common.get_dog(store.conn, dog_code)
        k9_common.require_not_retired(dog, "training")
        if when < timeutil.parse_stored_date(str(dog["born_on"])):
            raise ValidationError(
                "on_date must not precede the dog's birth", code="date_before_birth"
            )
        handler = k9_common.active_member(store.conn, handler_code, "handler")
        new_id = store.insert_audited(
            actor,
            "create",
            "k9_training",
            "INSERT INTO k9_training_sessions(dog_id, handler_id, on_date, kind, "
            "duration_minutes, result, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                dog["id"],
                handler["id"],
                timeutil.format_date(when),
                clean_kind,
                minutes,
                clean_result,
                clean_notes,
                stamp,
                stamp,
            ),
            {"dog": dog["code"], "kind": clean_kind, "minutes": minutes},
        )
    row = store.conn.execute(_TRAINING_SELECT + "WHERE t.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _TRAINING_FIELDS)


def list_training(
    conn: sqlite3.Connection,
    *,
    dog_code: str | None = None,
    handler_code: str | None = None,
    kind: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    clean_kind = validation.optional_choice(kind, "kind", vocab_k9.TRAINING_KINDS)
    dog_pk = records.record_id(k9_common.get_dog(conn, dog_code)) if dog_code else None
    handler_pk = members.member_id(conn, handler_code) if handler_code else None
    start = timeutil.parse_date(from_on, "from_on") if from_on else None
    end = timeutil.parse_date(to_on, "to_on") if to_on else None
    if start is not None and end is not None and end < start:
        raise ValidationError("to_on must not precede from_on", code="date_window_invalid")
    rows = conn.execute(
        _TRAINING_SELECT + "WHERE (? IS NULL OR t.dog_id = ?) AND (? IS NULL OR t.handler_id = ?) "
        "AND (? IS NULL OR t.kind = ?) AND (? IS NULL OR t.on_date >= ?) "
        "AND (? IS NULL OR t.on_date <= ?) ORDER BY t.on_date, t.id",
        (
            dog_pk,
            dog_pk,
            handler_pk,
            handler_pk,
            clean_kind,
            clean_kind,
            timeutil.format_date(start) if start else None,
            timeutil.format_date(start) if start else None,
            timeutil.format_date(end) if end else None,
            timeutil.format_date(end) if end else None,
        ),
    ).fetchall()
    return [records.row_dict(row, _TRAINING_FIELDS) for row in rows]


def weekly_training(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    week_start: str | None = None,
    target_minutes: int = vocab_k9.WEEKLY_TRAINING_TARGET_MINUTES,
) -> list[dict[str, object]]:
    """Minutes per non-retired dog in one ISO week against the target."""
    target = validation.require_int(target_minutes, "target_minutes", minimum=1, maximum=10080)
    if week_start:
        monday = timeutil.parse_date(week_start, "week_start")
        if monday.weekday() != 0:
            raise ValidationError("week_start must be a Monday", code="week_start_not_monday")
    else:
        when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
        monday = when - timedelta(days=when.weekday())
    sunday = monday + timedelta(days=6)
    rows = conn.execute(
        "SELECT d.code AS dog_code, d.status AS dog_status, "
        "h.code AS handler_code, COUNT(t.id) AS sessions, "
        "COALESCE(SUM(t.duration_minutes), 0) AS minutes, "
        "COALESCE(SUM(CASE WHEN t.result = 'pass' THEN 1 ELSE 0 END), 0) AS passes "
        "FROM k9_dogs d JOIN members h ON h.id = d.handler_id "
        "LEFT JOIN k9_training_sessions t ON t.dog_id = d.id "
        "AND t.on_date >= ? AND t.on_date <= ? "
        "WHERE d.status != 'retired' GROUP BY d.id ORDER BY minutes, d.code",
        (timeutil.format_date(monday), timeutil.format_date(sunday)),
    ).fetchall()
    report = []
    for row in rows:
        minutes = int(row["minutes"])
        report.append(
            {
                "dog_code": row["dog_code"],
                "dog_status": row["dog_status"],
                "handler_code": row["handler_code"],
                "week_start": timeutil.format_date(monday),
                "week_end": timeutil.format_date(sunday),
                "sessions": int(row["sessions"]),
                "passes": int(row["passes"]),
                "minutes": minutes,
                "target_minutes": target,
                "deficit_minutes": max(0, target - minutes),
                "met": minutes >= target,
            }
        )
    return report
