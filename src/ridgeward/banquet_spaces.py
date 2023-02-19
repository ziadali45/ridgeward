"""Banquet spaces: layout capacities, rental, and status.

A space is where an event happens: a ballroom, lodge, terrace,
barn, garden, or pavilion holding an exact guest capacity in
each layout -- seated, standing, theatre, cabaret -- at an
exact-cent rental. Spaces start ``closed``; opening is a
deliberate move, maintenance returns through ``closed``, and
retiring is terminal. A layout capacity never shrinks below
the guests of a live booking already holding that layout, and
repricing the rental never rewrites a booking already sold:
bookings snapshot the rental they were quoted.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, validation
from ridgeward.banquet_common import (
    apply_updates,
    clean_name,
    clean_notes,
    layout_capacity,
    move_status,
    num,
    register,
    require_reason,
)
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.vocab_banquet import (
    LAYOUT_CAPACITY_COLUMNS,
    LAYOUTS,
    MAX_RENTAL_CENTS,
    MAX_SPACE_CAPACITY,
    SPACE_KINDS,
    SPACE_STATUSES,
    SPACE_TRANSITIONS,
)

_SPACE_SELECT = (
    "SELECT s.*, "
    "(SELECT COUNT(*) FROM banquet_bookings b WHERE b.space_id = s.id) "
    "AS bookings_count, "
    "(SELECT COUNT(*) FROM banquet_bookings b WHERE b.space_id = s.id "
    "AND b.status IN ('enquiry', 'confirmed')) AS live_bookings, "
    "(SELECT COALESCE(SUM(b.guests), 0) FROM banquet_bookings b "
    "WHERE b.space_id = s.id AND b.status IN ('enquiry', 'confirmed')) "
    "AS live_guests, "
    "(SELECT COALESCE(SUM(b.total_cents), 0) FROM banquet_bookings b "
    "WHERE b.space_id = s.id AND b.status != 'cancelled') AS booked_cents "
    "FROM banquet_spaces s "
)
_SPACE_FIELDS_TEXT = (
    "id code name kind seated_capacity standing_capacity theatre_capacity "
    "cabaret_capacity rental_cents status status_reason bookings_count "
    "live_bookings live_guests booked_cents notes"
)
_SPACE_FIELDS: tuple[str, ...] = tuple(_SPACE_FIELDS_TEXT.split())
_CAPACITY_FIELDS = tuple(LAYOUT_CAPACITY_COLUMNS[layout] for layout in LAYOUTS)


def _space_dict(row: sqlite3.Row) -> dict[str, object]:
    space = records.row_dict(row, _SPACE_FIELDS)
    space["capacities"] = {
        layout: num(space, LAYOUT_CAPACITY_COLUMNS[layout]) for layout in LAYOUTS
    }
    return space


get_space = mapped_getter(
    _SPACE_SELECT + "WHERE s.code = ?", "banquet space", "space_not_found", _space_dict
)


def _capacity(value: int, field: str) -> int:
    return validation.require_int(value, field, minimum=0, maximum=MAX_SPACE_CAPACITY)


def create_space(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    seated_capacity: int,
    standing_capacity: int,
    theatre_capacity: int,
    cabaret_capacity: int,
    rental_cents: int,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "space code")
    capacities = (
        _capacity(seated_capacity, "seated_capacity"),
        _capacity(standing_capacity, "standing_capacity"),
        _capacity(theatre_capacity, "theatre_capacity"),
        _capacity(cabaret_capacity, "cabaret_capacity"),
    )
    if not any(capacities):
        raise ValidationError(
            "a space must hold guests in at least one layout", code="space_capacity_empty"
        )
    values = (
        clean_code,
        clean_name(name),
        validation.require_choice(kind, "kind", SPACE_KINDS),
        *capacities,
        validation.require_int(rental_cents, "rental_cents", minimum=0, maximum=MAX_RENTAL_CENTS),
        clean_notes(notes),
    )
    with store.write_transaction():
        register(
            store,
            actor,
            "space",
            clean_code,
            sql=(
                "INSERT INTO banquet_spaces(code, name, kind, seated_capacity, "
                "standing_capacity, theatre_capacity, cabaret_capacity, "
                "rental_cents, status, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'closed', ?, ?, ?)"
            ),
            values=values,
        )
    return get_space(store.conn, clean_code)


def list_spaces(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    status: str | None = None,
    layout: str | None = None,
    min_capacity: int | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    rows = records.filtered_rows(
        conn,
        _SPACE_SELECT,
        _SPACE_FIELDS,
        (
            ("s.kind", validation.optional_choice(kind, "kind", SPACE_KINDS)),
            ("s.status", validation.optional_choice(status, "status", SPACE_STATUSES)),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("s.code", "s.name"),
        order_by="s.code",
        mapper=_space_dict,
    )
    wanted = validation.optional_choice(layout, "layout", LAYOUTS)
    floor = (
        validation.require_int(min_capacity, "min_capacity", minimum=0, maximum=MAX_SPACE_CAPACITY)
        if min_capacity is not None
        else None
    )
    if wanted is not None and floor is not None:
        rows = [row for row in rows if layout_capacity(row, wanted) >= floor]
    elif wanted is not None:
        rows = [row for row in rows if layout_capacity(row, wanted) > 0]
    elif floor is not None:
        rows = [row for row in rows if max(layout_capacity(row, item) for item in LAYOUTS) >= floor]
    return rows


def _require_capacity_floor(
    conn: sqlite3.Connection, space: dict[str, object], updates: dict[str, object]
) -> None:
    """A layout capacity never shrinks below live bookings in it."""
    for layout in LAYOUTS:
        column = LAYOUT_CAPACITY_COLUMNS[layout]
        if column not in updates:
            continue
        row = conn.execute(
            "SELECT COALESCE(MAX(guests), 0) AS peak FROM banquet_bookings "
            "WHERE space_id = ? AND layout = ? AND status IN ('enquiry', 'confirmed')",
            (records.record_id(space), layout),
        ).fetchone()
        peak = int(row["peak"])
        if int(str(updates[column])) < peak:
            raise ConflictError(
                f"space {space['code']} {layout} capacity {updates[column]} "
                f"is below {peak} guests already booked in that layout",
                code="capacity_below_bookings",
            )


def update_space(
    store: Store,
    actor: str,
    space_code: str,
    *,
    name: str | None = None,
    seated_capacity: int | None = None,
    standing_capacity: int | None = None,
    theatre_capacity: int | None = None,
    cabaret_capacity: int | None = None,
    rental_cents: int | None = None,
    status: str | None = None,
    reason: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Rename, resize, reprice, open, close, maintain, or retire.

    Kind is identity, not a correction: a barn does not become
    a ballroom by update, because its bookings earned their
    layout capacities from the space as registered. Closing,
    maintenance, and retiring always state why.
    """
    clean_status = validation.require_choice(status, "status", SPACE_STATUSES) if status else None
    clean_reason = (
        require_reason(reason, f"move a space to {clean_status}")
        if clean_status in ("closed", "maintenance", "retired")
        else validation.optional_text(reason, "reason", max_length=300)
    )
    updates = validation.collect_updates(
        ("name", name, clean_name),
        (
            "seated_capacity",
            seated_capacity,
            validation.bounded("seated_capacity", MAX_SPACE_CAPACITY),
        ),
        (
            "standing_capacity",
            standing_capacity,
            validation.bounded("standing_capacity", MAX_SPACE_CAPACITY),
        ),
        (
            "theatre_capacity",
            theatre_capacity,
            validation.bounded("theatre_capacity", MAX_SPACE_CAPACITY),
        ),
        (
            "cabaret_capacity",
            cabaret_capacity,
            validation.bounded("cabaret_capacity", MAX_SPACE_CAPACITY),
        ),
        ("rental_cents", rental_cents, validation.bounded("rental_cents", MAX_RENTAL_CENTS)),
        ("notes", notes, clean_notes),
    )
    if clean_status is None and not updates:
        raise ValidationError("nothing to update", code="no_changes")
    with store.write_transaction():
        space = get_space(store.conn, space_code)
        if updates:
            _require_capacity_floor(store.conn, space, updates)
            merged = {field: updates.get(field, space[field]) for field in _CAPACITY_FIELDS}
            if not any(int(str(value)) for value in merged.values()):
                raise ValidationError(
                    "a space must hold guests in at least one layout",
                    code="space_capacity_empty",
                )
            apply_updates(
                store,
                actor,
                table="banquet_spaces",
                entity="banquet_space",
                record=space,
                updates=updates,
            )
            space = get_space(store.conn, space_code)
        if clean_status is not None and clean_status != space["status"]:
            records.require_transition(SPACE_TRANSITIONS, space, clean_status, "banquet space")
            move_status(store, actor, "space", space, clean_status, clean_reason)
        elif clean_status is not None and not updates:
            raise ValidationError("nothing to update", code="no_changes")
    return get_space(store.conn, space_code)


def require_open_space(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A space that may take a booking: exists and open."""
    space = get_space(conn, code)
    records.require_status(space, "open", "banquet space", "space_not_open")
    return space


def require_layout_capacity(space: dict[str, object], layout: str, guests: int) -> int:
    """The guests fit the layout exactly, or the booking refuses."""
    capacity = layout_capacity(space, layout)
    if guests > capacity:
        raise ConflictError(
            f"space {space['code']} holds {capacity} guest(s) {layout}, booking needs {guests}",
            code="capacity_exceeded",
        )
    return capacity
