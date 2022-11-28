"""Pool water quality checks in exact tenths.

A check records chlorine and pH as integer tenths -- 25 is
2.5 mg/L, 74 is pH 7.4 -- with an optional temperature in
tenths of a degree. Chlorine 10 to 30 and pH 72 to 78, both
inclusive, are in range. An out-of-range check on an open pool
closes it in the same write transaction, audited with the
figures that closed it; an in-range check never opens a pool
by itself, because opening is the earned move that reads the
latest check of the day. Checks belong to pool rooms only.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.spa_common import (
    chemistry_status,
    clean_notes,
    moment,
    move_status,
    water_in_range,
    window_rows,
)
from ridgeward.spa_rooms import get_room
from ridgeward.store import Store
from ridgeward.vocab_spa import (
    CHLORINE_MAX_X10,
    CHLORINE_MIN_X10,
    MAX_CHLORINE_X10,
    MAX_PH_X10,
    MAX_TEMPERATURE_X10,
    MIN_TEMPERATURE_X10,
    PH_MAX_X10,
    PH_MIN_X10,
    POOL_ROOM_KIND,
)

_CHECK_FIELDS_TEXT = "id room_code checked_at chlorine_x10 ph_x10 temperature_x10 notes"
_CHECK_FIELDS: tuple[str, ...] = tuple(_CHECK_FIELDS_TEXT.split())


def _check_dict(row: sqlite3.Row) -> dict[str, object]:
    check = records.row_dict(row, _CHECK_FIELDS)
    check["in_range"] = bool(int(row["in_range"]))
    check["chlorine_status"] = chemistry_status(
        int(row["chlorine_x10"]), CHLORINE_MIN_X10, CHLORINE_MAX_X10
    )
    check["ph_status"] = chemistry_status(int(row["ph_x10"]), PH_MIN_X10, PH_MAX_X10)
    return check


def record_water_check(
    store: Store,
    actor: str,
    *,
    room_code: str,
    chlorine_x10: int,
    ph_x10: int,
    temperature_x10: int | None = None,
    at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    chlorine = validation.require_int(
        chlorine_x10, "chlorine_x10", minimum=0, maximum=MAX_CHLORINE_X10
    )
    ph = validation.require_int(ph_x10, "ph_x10", minimum=0, maximum=MAX_PH_X10)
    temperature = validation.optional_int(
        temperature_x10, "temperature_x10", minimum=MIN_TEMPERATURE_X10, maximum=MAX_TEMPERATURE_X10
    )
    checked_at = moment(at, "at")
    in_range = water_in_range(chlorine, ph)
    with store.write_transaction():
        room = get_room(store.conn, room_code)
        if room["kind"] != POOL_ROOM_KIND:
            raise ConflictError(
                f"room {room['code']} is a {room['kind']}, not a pool; "
                "water checks belong to pools",
                code="room_not_pool",
            )
        recorded_stamp = timeutil.now_stamp()
        check_pk = records.insert(
            store.conn,
            "INSERT INTO spa_water_checks(room_id, checked_at, chlorine_x10, "
            "ph_x10, temperature_x10, in_range, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(room),
                timeutil.format_datetime(checked_at),
                chlorine,
                ph,
                temperature,
                1 if in_range else 0,
                clean_notes(notes),
                recorded_stamp,
                recorded_stamp,
            ),
        )
        store.audit(
            actor,
            "create",
            "spa_water_check",
            check_pk,
            {"room": room["code"], "chlorine_x10": chlorine, "ph_x10": ph, "in_range": in_range},
        )
        pool_closed = False
        if not in_range and room["status"] == "open":
            move_status(
                store,
                actor,
                "room",
                room,
                "closed",
                f"water out of range: chlorine_x10 {chlorine}, ph_x10 {ph}",
                extra={"chlorine_x10": chlorine, "ph_x10": ph},
            )
            pool_closed = True
    return {
        "id": check_pk,
        "room_code": room["code"],
        "checked_at": timeutil.format_datetime(checked_at),
        "chlorine_x10": chlorine,
        "ph_x10": ph,
        "temperature_x10": temperature,
        "in_range": in_range,
        "chlorine_status": chemistry_status(chlorine, CHLORINE_MIN_X10, CHLORINE_MAX_X10),
        "ph_status": chemistry_status(ph, PH_MIN_X10, PH_MAX_X10),
        "pool_closed": pool_closed,
        "room_status": "closed" if pool_closed else room["status"],
        "notes": clean_notes(notes),
    }


def list_water_checks(
    conn: sqlite3.Connection,
    *,
    room_code: str | None = None,
    out_of_range_only: bool = False,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    rows = window_rows(
        conn,
        "SELECT w.*, r.code AS room_code FROM spa_water_checks w "
        "JOIN spa_rooms r ON r.id = w.room_id ",
        equals=(
            ("w.room_id", records.record_id(get_room(conn, room_code)) if room_code else None),
            ("w.in_range", 0 if out_of_range_only else None),
        ),
        date_column="w.checked_at",
        from_on=from_on,
        to_on=to_on,
        order_by="w.checked_at, w.id",
    )
    return [_check_dict(row) for row in rows]
