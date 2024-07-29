"""Event protests: a timed challenge and an audited amendment.

A protest is filed against one entry's result inside the event's
protest window, counted from the scheduled end. The jury upholds it
only with a concrete amendment (a new outcome, a corrected exact
finish time, or both), which lands on the result in the same
transaction and is audited with the old and new values; rejecting
it changes nothing but the protest itself. Either way the decision
is final: a decided protest cannot be decided again.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import event_entries, event_register, event_results, records, timeutil, validation
from ridgeward import vocab_events as vocab
from ridgeward.errors import ConflictError, DuplicateError, ValidationError
from ridgeward.store import Store

_PROTEST_SELECT = (
    "SELECT pr.*, e.code AS event_code, en.code AS entry_code, "
    "en.entrant_name AS entrant_name FROM event_protests pr "
    "JOIN events e ON e.id = pr.event_id "
    "JOIN event_entries en ON en.id = pr.entry_id "
)
_PROTEST_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code event_code entry_code entrant_name filed_by filed_at grounds status "
    "decided_at decision_notes amended_outcome amended_finish_time_ms notes"
)


def get_protest(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _PROTEST_SELECT + "WHERE pr.code = ?", code, "event protest", "protest_not_found"
    )
    return records.row_dict(row, _PROTEST_FIELDS)


def file_protest(
    store: Store,
    actor: str,
    code: str,
    *,
    entry_code: str,
    filed_by: str,
    grounds: str,
    at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "protest code")
    filer = validation.require_text(filed_by, "filed_by", max_length=160)
    clean_grounds = validation.require_text(grounds, "grounds", max_length=500)
    when = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    with store.write_transaction():
        entry = event_entries.get_entry(store.conn, entry_code)
        event = event_register.get_event(store.conn, str(entry["event_code"]))
        if event["status"] not in ("running", "completed"):
            raise ConflictError(
                f"event {event['code']} is {event['status']}; there is no result to protest yet",
                code="event_not_running",
            )
        if event_results.get_result(store.conn, entry_code) is None:
            raise ConflictError(
                f"entry {entry['code']} has no result to protest", code="result_missing"
            )
        starts = timeutil.parse_stored_datetime(str(event["starts_at"]))
        deadline = timeutil.parse_stored_datetime(str(event["ends_at"])) + timedelta(
            minutes=int(str(event["protest_window_minutes"]))
        )
        if when < starts:
            raise ValidationError(
                f"protest at {timeutil.format_datetime(when)} is before the event starts",
                code="protest_before_start",
            )
        if when > deadline:
            raise ConflictError(
                f"the protest window for {event['code']} closed at "
                f"{timeutil.format_datetime(deadline)}",
                code="protest_window_closed",
            )
        records.ensure_code_available(
            store.conn, "event_protests", clean_code, "event protest", "duplicate_protest_code"
        )
        open_one = store.conn.execute(
            "SELECT code FROM event_protests WHERE entry_id = ? AND status = 'filed'",
            (entry["id"],),
        ).fetchone()
        if open_one is not None:
            raise DuplicateError(
                f"entry {entry['code']} already has open protest {open_one['code']}",
                code="duplicate_open_protest",
            )
        store.insert_audited(
            actor,
            "file",
            "event_protest",
            "INSERT INTO event_protests(code, event_id, entry_id, filed_by, filed_at, "
            "grounds, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'filed', ?, ?, ?)",
            (
                clean_code,
                event["id"],
                entry["id"],
                filer,
                timeutil.format_datetime(when),
                clean_grounds,
                *event_register.notes_and_stamps(notes),
            ),
            {"code": clean_code, "entry": entry["code"], "event": event["code"]},
        )
    return get_protest(store.conn, clean_code)


def list_protests(
    conn: records.Connection,
    *,
    event_code: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.PROTEST_STATUSES)
    event_pk = records.record_id(event_register.get_event(conn, event_code)) if event_code else None
    rows = conn.execute(
        _PROTEST_SELECT + "WHERE (? IS NULL OR pr.event_id = ?) AND (? IS NULL OR pr.status = ?) "
        "ORDER BY pr.filed_at, pr.code",
        (event_pk, event_pk, clean_status, clean_status),
    ).fetchall()
    return [records.row_dict(row, _PROTEST_FIELDS) for row in rows]
