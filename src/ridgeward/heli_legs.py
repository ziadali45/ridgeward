"""Flight legs: hoist, short-haul, landing, hover, and ferry records.

Legs belong to a launched flight. Hoist and short-haul loads are
capped by the limits in ``vocab``; a leg cannot end before it starts,
and only one leg per flight is open at a time.
"""

from __future__ import annotations

import sqlite3

from ridgeward import heli, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_LEG_SELECT = (
    "SELECT l.*, f.code AS flight_code FROM flight_legs l "
    "JOIN flight_requests f ON f.id = l.request_id "
)
_LEG_FIELDS = ("id", "flight_code", "kind", "started_at", "ended_at", "load_kg", "notes")
_LOAD_LIMITS = {"hoist": vocab.HOIST_MAX_LOAD_KG, "short_haul": vocab.SHORT_HAUL_MAX_LOAD_KG}


def add_leg(
    store: Store,
    actor: str,
    *,
    flight_code: str,
    kind: str,
    started_at: str | None = None,
    ended_at: str | None = None,
    load_kg: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab.FLIGHT_LEG_KINDS)
    started = (
        timeutil.parse_datetime(started_at, "started_at") if started_at else timeutil.now_utc()
    )
    if started > timeutil.now_utc():
        raise ValidationError("started_at must not be in the future", code="date_in_future")
    ended = timeutil.parse_datetime(ended_at, "ended_at") if ended_at else None
    if ended is not None and ended < started:
        raise ValidationError("ended_at must not precede started_at", code="leg_window_invalid")
    clean_load = validation.optional_int(load_kg, "load_kg", minimum=0, maximum=5000)
    limit = _LOAD_LIMITS.get(clean_kind)
    if limit is not None and clean_load is not None and clean_load > limit:
        raise ValidationError(
            f"{clean_kind} load {clean_load} kg exceeds the {limit} kg limit",
            code="leg_load_exceeded",
        )
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        flight = heli.get_flight(store.conn, flight_code)
        if flight["status"] != "launched":
            raise ConflictError(
                f"flight {flight['code']} is {flight['status']}; legs need a launched flight",
                code="flight_not_launched",
            )
        open_leg = store.conn.execute(
            "SELECT id, kind FROM flight_legs WHERE request_id = ? AND ended_at IS NULL",
            (flight["id"],),
        ).fetchone()
        if open_leg is not None and ended is None:
            raise ConflictError(
                f"flight {flight['code']} already has an open {open_leg['kind']} leg; "
                "close it before starting another",
                code="flight_leg_open",
            )
        new_id = records.insert(
            store.conn,
            "INSERT INTO flight_legs(request_id, kind, started_at, ended_at, load_kg, "
            "notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                flight["id"],
                clean_kind,
                timeutil.format_datetime(started),
                timeutil.format_datetime(ended) if ended else None,
                clean_load,
                clean_notes,
                timeutil.now_stamp(),
            ),
        )
        store.audit(
            actor,
            "add_leg",
            "flight_request",
            records.record_id(flight),
            {"code": flight["code"], "kind": clean_kind, "load_kg": clean_load},
        )
    row = store.conn.execute(_LEG_SELECT + "WHERE l.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _LEG_FIELDS)


def close_leg(
    store: Store, actor: str, *, flight_code: str, ended_at: str | None = None
) -> dict[str, object]:
    ended = timeutil.parse_datetime(ended_at, "ended_at") if ended_at else timeutil.now_utc()
    with store.write_transaction():
        flight = heli.get_flight(store.conn, flight_code)
        row = store.conn.execute(
            _LEG_SELECT + "WHERE l.request_id = ? AND l.ended_at IS NULL "
            "ORDER BY l.id DESC LIMIT 1",
            (flight["id"],),
        ).fetchone()
        if row is None:
            raise ConflictError(
                f"flight {flight['code']} has no open leg", code="flight_leg_not_open"
            )
        if timeutil.format_datetime(ended) < str(row["started_at"]):
            raise ValidationError("ended_at must not precede started_at", code="leg_window_invalid")
        store.conn.execute(
            "UPDATE flight_legs SET ended_at = ? WHERE id = ?",
            (timeutil.format_datetime(ended), row["id"]),
        )
        store.audit(
            actor,
            "close_leg",
            "flight_request",
            records.record_id(flight),
            {"code": flight["code"], "leg": row["id"]},
        )
    closed = store.conn.execute(_LEG_SELECT + "WHERE l.id = ?", (row["id"],)).fetchone()
    return records.row_dict(closed, _LEG_FIELDS)


def list_legs(conn: sqlite3.Connection, flight_code: str) -> list[dict[str, object]]:
    flight = heli.get_flight(conn, flight_code)
    return records.list_rows(
        conn,
        _LEG_SELECT + "WHERE l.request_id = ? ORDER BY l.started_at, l.id",
        (flight["id"],),
        _LEG_FIELDS,
    )
