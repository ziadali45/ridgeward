"""Spa therapist shift windows.

A shift is one therapist on the floor from one exact moment to
another, at most sixteen hours. A therapist cannot hold two
overlapping shifts; windows that merely touch -- one shift
ending as the next begins -- are fine. A booking is earned only
inside a shift: the treatment and its whole turnaround buffer
must fit within one window, so the last guest of a shift still
leaves the room cleaned before the therapist goes home.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from ridgeward import records, timeutil, validation
from ridgeward.dining_common import (
    clean_notes,
    mapped_getter,
)
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.spa_common import (
    buffered_end,
    register,
)
from ridgeward.spa_therapists import get_therapist
from ridgeward.store import Store
from ridgeward.tour_common import window_rows
from ridgeward.vocab_spa import MAX_SHIFT_MINUTES

_SHIFT_SELECT = (
    "SELECT s.*, th.code AS therapist_code, m.code AS member_code, "
    "(SELECT COUNT(*) FROM spa_bookings b WHERE b.therapist_id = s.therapist_id "
    "AND b.starts_at >= s.starts_at AND b.ends_at <= s.ends_at "
    "AND b.status IN ('booked', 'confirmed', 'completed', 'no_show')) "
    "AS bookings_count "
    "FROM spa_shifts s "
    "JOIN spa_therapists th ON th.id = s.therapist_id "
    "JOIN members m ON m.id = th.member_id "
)
_SHIFT_FIELDS_TEXT = "id code therapist_code member_code starts_at ends_at bookings_count notes"
_SHIFT_FIELDS: tuple[str, ...] = tuple(_SHIFT_FIELDS_TEXT.split())


def _shift_dict(row: sqlite3.Row) -> dict[str, object]:
    shift = records.row_dict(row, _SHIFT_FIELDS)
    start = timeutil.parse_stored_datetime(str(shift["starts_at"]))
    end = timeutil.parse_stored_datetime(str(shift["ends_at"]))
    shift["minutes"] = int((end - start).total_seconds()) // 60
    return shift


get_shift = mapped_getter(
    _SHIFT_SELECT + "WHERE s.code = ?", "spa shift", "shift_not_found", _shift_dict
)


def create_shift(
    store: Store,
    actor: str,
    *,
    code: str,
    therapist_code: str,
    starts_at: str,
    ends_at: str,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "shift code")
    start = timeutil.parse_datetime(starts_at, "starts_at")
    end = timeutil.parse_datetime(ends_at, "ends_at")
    minutes = int((end - start).total_seconds()) // 60
    if end <= start or minutes > MAX_SHIFT_MINUTES:
        raise ValidationError(
            f"shift must run 1 to {MAX_SHIFT_MINUTES} minutes, got {minutes}",
            code="invalid_interval",
        )
    start_text = timeutil.format_datetime(start)
    end_text = timeutil.format_datetime(end)
    with store.write_transaction():
        therapist = get_therapist(store.conn, therapist_code)
        clash = store.conn.execute(
            "SELECT code, starts_at, ends_at FROM spa_shifts "
            "WHERE therapist_id = ? AND starts_at < ? AND ends_at > ? "
            "ORDER BY starts_at LIMIT 1",
            (records.record_id(therapist), end_text, start_text),
        ).fetchone()
        if clash is not None:
            raise ConflictError(
                f"therapist {therapist['code']} already on shift {clash['code']} "
                f"{clash['starts_at']} to {clash['ends_at']}",
                code="shift_overlap",
            )
        register(
            store,
            actor,
            "shift",
            clean_code,
            sql=(
                "INSERT INTO spa_shifts(code, therapist_id, starts_at, ends_at, "
                "notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(therapist),
                start_text,
                end_text,
                clean_notes(notes),
            ),
        )
    return get_shift(store.conn, clean_code)


def list_shifts(
    conn: sqlite3.Connection,
    *,
    therapist_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    rows = window_rows(
        conn,
        _SHIFT_SELECT,
        equals=(
            (
                "s.therapist_id",
                records.record_id(get_therapist(conn, therapist_code)) if therapist_code else None,
            ),
        ),
        date_column="s.starts_at",
        from_on=from_on,
        to_on=to_on,
        order_by="s.starts_at, s.code",
    )
    return [_shift_dict(row) for row in rows]


def require_shift_cover(
    conn: sqlite3.Connection,
    therapist: dict[str, object],
    starts_at: datetime,
    ends_at: datetime,
    turnaround_minutes: int,
) -> dict[str, object]:
    """One shift covering a treatment plus its turnaround buffer.

    The buffered end must land inside the shift: a treatment
    ending exactly at the shift end with buffer still to run
    is refused, while a buffered end exactly at the shift end
    is covered.
    """
    free_at = buffered_end(ends_at, turnaround_minutes)
    row = conn.execute(
        "SELECT * FROM spa_shifts WHERE therapist_id = ? "
        "AND starts_at <= ? AND ends_at >= ? ORDER BY starts_at LIMIT 1",
        (
            records.record_id(therapist),
            timeutil.format_datetime(starts_at),
            timeutil.format_datetime(free_at),
        ),
    ).fetchone()
    if row is None:
        raise ConflictError(
            f"therapist {therapist['code']} has no shift covering "
            f"{timeutil.format_datetime(starts_at)} to "
            f"{timeutil.format_datetime(free_at)} including turnaround",
            code="therapist_not_on_shift",
        )
    return {"code": str(row["code"]), "starts_at": str(row["starts_at"])}


def shift_minutes_in_window(
    conn: sqlite3.Connection, therapist_pk: int, from_on: str | None, to_on: str | None
) -> int:
    """Exact shift minutes for one therapist starting in a window."""
    total = 0
    for row in conn.execute(
        "SELECT starts_at, ends_at FROM spa_shifts WHERE therapist_id = ? "
        "AND (? IS NULL OR date(starts_at) >= ?) "
        "AND (? IS NULL OR date(starts_at) <= ?)",
        (therapist_pk, from_on, from_on, to_on, to_on),
    ).fetchall():
        start = timeutil.parse_stored_datetime(str(row["starts_at"]))
        end = timeutil.parse_stored_datetime(str(row["ends_at"]))
        total += int((end - start).total_seconds()) // 60
    return total
