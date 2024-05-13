"""Shifts and assignments, with conflict and certification rules.

Assignment is the safety-critical write: the member must be active, hold
every certification the role requires on the shift date, and not already
be rostered on an overlapping shift. All checks re-read inside the write
transaction so two dispatchers cannot double-book the same patroller.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import records, timeutil, validation, vocab, zones
from ridgeward.errors import (
    ConflictError,
    ValidationError,
)
from ridgeward.store import Store

MAX_SHIFT_HOURS = 16


_SHIFT_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code zone_code starts_at ends_at min_staff status notes assigned_count"
)
_shift_dict = records.row_mapper(_SHIFT_FIELDS)


_SHIFT_SELECT = (
    "SELECT s.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM assignments a WHERE a.shift_id = s.id "
    " AND a.status IN ('assigned', 'confirmed')) AS assigned_count "
    "FROM shifts s JOIN zones z ON z.id = s.zone_id "
)


get_shift = records.code_getter(
    _SHIFT_SELECT + "WHERE s.code = ?", _SHIFT_FIELDS, "shift", "shift_not_found"
)


def create_shift(
    store: Store,
    actor: str,
    *,
    code: str,
    zone_code: str,
    starts_at: str,
    ends_at: str,
    min_staff: int = 2,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "shift code")
    starts, ends = timeutil.event_window(
        starts_at, ends_at, message="ends_at must be after starts_at", code="shift_window_invalid"
    )
    if ends - starts > timedelta(hours=MAX_SHIFT_HOURS):
        raise ValidationError(
            f"a shift may not exceed {MAX_SHIFT_HOURS} hours", code="shift_too_long"
        )
    clean_min = validation.require_int(min_staff, "min_staff", minimum=1, maximum=50)
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code)
        records.ensure_code_available(
            store.conn, "shifts", clean_code, label="shift", error_code="duplicate_shift_code"
        )
        store.insert_register(
            actor,
            "shift",
            "INSERT INTO shifts(code, zone_id, starts_at, ends_at, min_staff, status, "
            "notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'planned', ?, ?, ?)",
            (
                clean_code,
                zone_pk,
                timeutil.format_datetime(starts),
                timeutil.format_datetime(ends),
                clean_min,
                clean_notes,
            ),
            clean_code,
        )
    return get_shift(store.conn, clean_code)


def _shift_guard(_store: Store, shift: dict[str, object], status: str) -> None:
    if shift["status"] == "cancelled" and status != "cancelled":
        raise ConflictError(
            f"shift {shift['code']} is cancelled and cannot be reopened", code="shift_cancelled"
        )


set_shift_status = records.status_setter(
    get_shift, vocab.SHIFT_STATUSES, "shifts", "shift", "shift", guard=_shift_guard
)


def list_shifts(
    conn: records.Connection,
    *,
    zone_code: str | None = None,
    status: str | None = None,
    from_at: str | None = None,
    to_at: str | None = None,
    limit: int = 500,
) -> list[dict[str, object]]:
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    clean_status = validation.optional_choice(status, "status", vocab.SHIFT_STATUSES)
    window_start = (
        timeutil.format_datetime(timeutil.parse_datetime(from_at, "from")) if from_at else None
    )
    window_end = timeutil.format_datetime(timeutil.parse_datetime(to_at, "to")) if to_at else None
    if window_start and window_end and window_end <= window_start:
        raise ValidationError("--to must be after --from", code="shift_window_invalid")
    rows = conn.execute(
        _SHIFT_SELECT + "WHERE (? IS NULL OR s.zone_id = ?) AND (? IS NULL OR s.status = ?) "
        "AND (? IS NULL OR s.ends_at > ?) AND (? IS NULL OR s.starts_at < ?) "
        "ORDER BY s.starts_at, s.code LIMIT ?",
        (
            zone_pk,
            zone_pk,
            clean_status,
            clean_status,
            window_start,
            window_start,
            window_end,
            window_end,
            limit,
        ),
    ).fetchall()
    return [_shift_dict(row) for row in rows]
