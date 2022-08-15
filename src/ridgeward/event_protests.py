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

import sqlite3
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
_PROTEST_FIELDS_TEXT = (
    "id code event_code entry_code entrant_name filed_by filed_at grounds status "
    "decided_at decision_notes amended_outcome amended_finish_time_ms notes"
)
_PROTEST_FIELDS: tuple[str, ...] = tuple(_PROTEST_FIELDS_TEXT.split())


def get_protest(conn: sqlite3.Connection, code: str) -> dict[str, object]:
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
                validation.optional_text(notes, "notes"),
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"code": clean_code, "entry": entry["code"], "event": event["code"]},
        )
    return get_protest(store.conn, clean_code)


def list_protests(
    conn: sqlite3.Connection,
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


def decide_protest(
    store: Store,
    actor: str,
    code: str,
    *,
    decision: str,
    outcome: str | None = None,
    finish_time_ms: int | None = None,
    at: str | None = None,
    decision_notes: str | None = None,
) -> dict[str, object]:
    """Uphold with an amendment, or reject; the decision is final."""
    clean_decision = validation.require_choice(decision, "decision", vocab.PROTEST_DECISIONS)
    clean_outcome = validation.optional_choice(outcome, "outcome", vocab.RESULT_OUTCOMES)
    when = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    notes = validation.optional_text(decision_notes, "decision_notes", max_length=500)
    with store.write_transaction():
        protest = get_protest(store.conn, code)
        if protest["status"] != "filed":
            raise ConflictError(
                f"protest {protest['code']} was already {protest['status']}",
                code="protest_already_decided",
            )
        if when < timeutil.parse_stored_datetime(str(protest["filed_at"])):
            raise ValidationError(
                f"decision at {timeutil.format_datetime(when)} is before the "
                f"protest was filed {protest['filed_at']}",
                code="decision_before_filing",
            )
        amended_outcome: str | None = None
        amended_ms: int | None = None
        if clean_decision == "rejected":
            if clean_outcome is not None or finish_time_ms is not None:
                raise ValidationError(
                    "a rejected protest amends nothing; drop the amendment",
                    code="amendment_not_allowed",
                )
        else:
            result = event_results.get_result(store.conn, str(protest["entry_code"]))
            if result is None:  # pragma: no cover - filing required one
                raise ConflictError("the protested result is gone", code="result_missing")
            amended_outcome = clean_outcome or str(result["outcome"])
            if amended_outcome == "finished" and finish_time_ms is None:
                kept = result["finish_time_ms"]
                amended_ms = int(str(kept)) if kept is not None else None
            else:
                amended_ms = event_results.result_shape(amended_outcome, finish_time_ms)
            if amended_outcome == result["outcome"] and amended_ms == result["finish_time_ms"]:
                raise ValidationError(
                    "an upheld protest must actually amend the result",
                    code="amendment_no_change",
                )
            store.conn.execute(
                "UPDATE event_results SET outcome = ?, finish_time_ms = ?, "
                "amendments = amendments + 1, updated_at = ? WHERE id = ?",
                (amended_outcome, amended_ms, timeutil.now_stamp(), result["id"]),
            )
            store.audit(
                actor,
                "amend",
                "event_result",
                records.record_id(result),
                {
                    "entry": protest["entry_code"],
                    "protest": protest["code"],
                    "from_outcome": result["outcome"],
                    "to_outcome": amended_outcome,
                    "from_finish_time_ms": result["finish_time_ms"],
                    "to_finish_time_ms": amended_ms,
                },
            )
        store.conn.execute(
            "UPDATE event_protests SET status = ?, decided_at = ?, "
            "decision_notes = ?, amended_outcome = ?, "
            "amended_finish_time_ms = ?, updated_at = ? WHERE id = ?",
            (
                clean_decision,
                timeutil.format_datetime(when),
                notes,
                amended_outcome,
                amended_ms,
                timeutil.now_stamp(),
                protest["id"],
            ),
        )
        store.audit(
            actor,
            "decide",
            "event_protest",
            records.record_id(protest),
            {"code": protest["code"], "decision": clean_decision},
        )
    decided = get_protest(store.conn, code)
    decided["result"] = event_results.get_result(store.conn, str(decided["entry_code"]))
    return decided
