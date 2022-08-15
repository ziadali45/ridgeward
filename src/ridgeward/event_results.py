"""Event results: exact-millisecond finishes and honest rankings.

A finisher's time is an exact integer of milliseconds; DNF, DQ, and
DNS carry no time at all, so a non-finish can never sort as a fast
zero. Rankings give tied finishers the same rank and skip the next
(1, 2, 2, 4), and every finisher's gap to the winner is exact.
One result per entry: changing it afterwards is a protest's job,
audited as an amendment, never a quiet overwrite.
"""

from __future__ import annotations

import sqlite3

from ridgeward import event_entries, event_register, records, timeutil, validation
from ridgeward import vocab_events as vocab
from ridgeward.errors import ConflictError, DuplicateError, ValidationError
from ridgeward.store import Store

_RESULT_SELECT = (
    "SELECT r.*, en.code AS entry_code, en.entrant_name AS entrant_name, "
    "en.category AS category, en.bib_number AS bib_number, "
    "e.code AS event_code FROM event_results r "
    "JOIN event_entries en ON en.id = r.entry_id "
    "JOIN events e ON e.id = r.event_id "
)
_RESULT_FIELDS_TEXT = (
    "id entry_code entrant_name category bib_number event_code outcome "
    "finish_time_ms recorded_at amendments notes"
)
_RESULT_FIELDS: tuple[str, ...] = tuple(_RESULT_FIELDS_TEXT.split())


def result_shape(outcome: str, finish_time_ms: int | None) -> int | None:
    """A finish time belongs to a finisher, and only to a finisher."""
    if outcome == "finished":
        return validation.require_int(
            finish_time_ms, "finish_time_ms", minimum=1, maximum=vocab.MAX_FINISH_TIME_MS
        )
    if finish_time_ms is not None:
        raise ValidationError(
            f"a {outcome} result carries no finish time", code="finish_time_not_allowed"
        )
    return None


def get_result(conn: sqlite3.Connection, entry_code: str) -> dict[str, object] | None:
    entry = event_entries.get_entry(conn, entry_code)
    row = conn.execute(_RESULT_SELECT + "WHERE r.entry_id = ?", (entry["id"],)).fetchone()
    return records.row_dict(row, _RESULT_FIELDS) if row is not None else None


def record_result(
    store: Store,
    actor: str,
    *,
    entry_code: str,
    outcome: str,
    finish_time_ms: int | None = None,
    at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_outcome = validation.require_choice(outcome, "outcome", vocab.RESULT_OUTCOMES)
    finish_ms = result_shape(clean_outcome, finish_time_ms)
    when = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    with store.write_transaction():
        entry = event_entries.get_entry(store.conn, entry_code)
        event = event_register.get_event(store.conn, str(entry["event_code"]))
        if event["status"] != "running":
            raise ConflictError(
                f"event {event['code']} is {event['status']}; results need it running",
                code="event_not_running",
            )
        if when < timeutil.parse_stored_datetime(str(event["starts_at"])):
            raise ValidationError(
                f"result at {timeutil.format_datetime(when)} is before the "
                f"event starts {event['starts_at']}",
                code="result_before_start",
            )
        if clean_outcome == "dns":
            if entry["status"] != "entered":
                raise ConflictError(
                    f"entry {entry['code']} is {entry['status']}; DNS is for an "
                    "entered racer who never checked in",
                    code="entry_not_dns",
                )
        elif entry["status"] != "checked_in":
            raise ConflictError(
                f"entry {entry['code']} is {entry['status']}; a {clean_outcome} "
                "result needs a checked-in racer",
                code="entry_not_checked_in",
            )
        if get_result(store.conn, entry_code) is not None:
            raise DuplicateError(
                f"entry {entry['code']} already has a result; amend it by protest",
                code="duplicate_result",
            )
        store.insert_audited(
            actor,
            "record",
            "event_result",
            "INSERT INTO event_results(entry_id, event_id, outcome, finish_time_ms, "
            "recorded_at, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                entry["id"],
                event["id"],
                clean_outcome,
                finish_ms,
                timeutil.format_datetime(when),
                validation.optional_text(notes, "notes"),
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {
                "entry": entry["code"],
                "event": event["code"],
                "outcome": clean_outcome,
                "finish_time_ms": finish_ms,
            },
        )
    recorded = get_result(store.conn, entry_code)
    if recorded is None:  # pragma: no cover - the insert just landed
        raise ConflictError("result vanished after recording", code="result_missing")
    return recorded


def _ranked(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """Finishers ranked with ties; non-finishers listed after, unranked."""
    finishers = [row for row in rows if row["outcome"] == "finished"]
    others = [row for row in rows if row["outcome"] != "finished"]
    finishers.sort(key=lambda row: (int(str(row["finish_time_ms"])), str(row["entry_code"])))
    others.sort(key=lambda row: (str(row["outcome"]), str(row["entry_code"])))
    winner_ms = int(str(finishers[0]["finish_time_ms"])) if finishers else None
    ranked: list[dict[str, object]] = []
    rank = 0
    previous_ms: int | None = None
    for position, row in enumerate(finishers, start=1):
        finish_ms = int(str(row["finish_time_ms"]))
        if finish_ms != previous_ms:
            rank = position
            previous_ms = finish_ms
        ranked.append(
            {
                **row,
                "rank": rank,
                "gap_ms": finish_ms - winner_ms if winner_ms is not None else None,
            }
        )
    ranked.extend({**row, "rank": None, "gap_ms": None} for row in others)
    return ranked


def list_results(
    conn: sqlite3.Connection,
    *,
    event_code: str,
    category: str | None = None,
    outcome: str | None = None,
) -> list[dict[str, object]]:
    event = event_register.get_event(conn, event_code)
    clean_outcome = validation.optional_choice(outcome, "outcome", vocab.RESULT_OUTCOMES)
    clean_category = validation.optional_text(category, "category", max_length=40) or None
    rows = conn.execute(
        _RESULT_SELECT + "WHERE r.event_id = ? AND (? IS NULL OR en.category = ?) "
        "AND (? IS NULL OR r.outcome = ?)",
        (event["id"], clean_category, clean_category, clean_outcome, clean_outcome),
    ).fetchall()
    return _ranked([records.row_dict(row, _RESULT_FIELDS) for row in rows])


def podiums(conn: sqlite3.Connection, *, event_code: str) -> dict[str, object]:
    """The top three ranks of every category; ties widen the podium."""
    event = event_register.get_event(conn, event_code)
    rows = conn.execute(
        _RESULT_SELECT + "WHERE r.event_id = ? AND r.outcome = 'finished'", (event["id"],)
    ).fetchall()
    by_category: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        record = records.row_dict(row, _RESULT_FIELDS)
        by_category.setdefault(str(record["category"]), []).append(record)
    categories: list[dict[str, object]] = []
    for category in sorted(by_category):
        ranked = _ranked(by_category[category])
        places = [row for row in ranked if int(str(row["rank"])) <= 3]
        categories.append({"category": category, "finishers": len(ranked), "podium": places})
    return {
        "event_code": event["code"],
        "event_status": event["status"],
        "categories": categories,
        "podium_places": sum(len(records.dict_list(c["podium"], "podium")) for c in categories),
    }
