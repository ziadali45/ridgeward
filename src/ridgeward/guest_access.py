"""Accessibility services: adaptive lessons, sit-ski, and guides.

A request books a guest for a whole-minute window (15 to 720
minutes) as an adaptive lesson, a sit-ski, adaptive equipment, or
a guided tour. Sit-ski and equipment requests link inventory by
code -- the rental fleet item that will be held for the window --
and lessons and tours are confirmed only once a guide, an active
member, stands assigned. Live requests (requested, assigned,
confirmed) hold both their guide and their inventory: an
overlapping booking of either is refused, with back-to-back
windows sharing an endpoint allowed. Completed is earned from
confirmed, never reached directly from requested.
"""

from __future__ import annotations

from datetime import datetime
from functools import partial

from ridgeward import guest_common as gc
from ridgeward import members, records, school_rentals, snowmaking_common, timeutil, validation
from ridgeward import vocab_guest as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_SELECT = (
    "SELECT a.*, i.code AS equipment_code, i.kind AS equipment_kind, "
    "m.code AS guide_code, m.name AS guide_name "
    "FROM guest_access_requests a "
    "LEFT JOIN rental_items i ON i.id = a.rental_item_id "
    "LEFT JOIN members m ON m.id = a.guide_member_id "
)
_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code guest_name kind starts_at ends_at duration_minutes equipment_code "
    "equipment_kind guide_code guide_name companions needs status notes"
)

_transition = partial(
    records.audited_update, table="guest_access_requests", entity="guest_access_request"
)
get_request = records.code_getter(
    _SELECT + "WHERE a.code = ?", _FIELDS, "accessibility request", "access_request_not_found"
)


def _require_no_overlap(
    conn: records.Connection,
    *,
    column: str,
    owner_id: int,
    starts: datetime,
    ends: datetime,
    exclude_id: int | None,
    label: str,
    error_code: str,
) -> None:
    """Refuse a live window overlapping the same guide or inventory.

    Windows are half-open: one ending at 11:00 and the next
    starting at 11:00 share the endpoint and both stand.
    """
    row = conn.execute(
        f"SELECT code, starts_at, ends_at FROM guest_access_requests "
        f"WHERE {column} = ? AND status IN ('requested', 'assigned', 'confirmed') "
        "AND starts_at < ? AND ? < ends_at AND (? IS NULL OR id != ?) "
        "ORDER BY starts_at LIMIT 1",
        (
            owner_id,
            timeutil.format_datetime(ends),
            timeutil.format_datetime(starts),
            exclude_id,
            exclude_id,
        ),
    ).fetchone()
    if row is not None:
        raise ConflictError(
            f"{label} is already booked by request {row['code']} "
            f"from {row['starts_at']} to {row['ends_at']}",
            code=error_code,
        )


def _equipment_id(conn: records.Connection, kind: str, equipment_code: str | None) -> int | None:
    """The rental inventory a request holds, resolved by its code."""
    if equipment_code is None:
        if kind in vocab.EQUIPMENT_REQUIRED_KINDS:
            raise ValidationError(
                f"a {kind} request requires --equipment naming the inventory code",
                code="equipment_required",
            )
        return None
    item = school_rentals.get_item(conn, equipment_code)
    if item["status"] in ("maintenance", "retired"):
        raise ConflictError(
            f"rental item {item['code']} is {item['status']} and cannot be held",
            code="equipment_unavailable",
        )
    return records.record_id(item)


def create_request(
    store: Store,
    actor: str,
    code: str,
    *,
    guest_name: str,
    kind: str,
    starts_at: str,
    ends_at: str,
    equipment_code: str | None = None,
    companions: int = 0,
    needs: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "accessibility request code")
    clean_kind = validation.require_choice(kind, "kind", vocab.ACCESS_KINDS)
    starts = timeutil.parse_datetime(starts_at, "starts_at")
    ends = timeutil.parse_datetime(ends_at, "ends_at")
    duration = gc.minutes_between(starts, ends)
    if duration < vocab.MIN_ACCESS_MINUTES or duration > vocab.MAX_ACCESS_MINUTES:
        raise ValidationError(
            f"accessibility window must be {vocab.MIN_ACCESS_MINUTES} to "
            f"{vocab.MAX_ACCESS_MINUTES} minutes, got {duration}",
            code="invalid_duration",
        )
    clean_companions = validation.require_int(
        companions, "companions", minimum=0, maximum=vocab.MAX_COMPANIONS
    )
    with store.write_transaction():
        item_id = _equipment_id(store.conn, clean_kind, equipment_code)
        if item_id is not None:
            _require_no_overlap(
                store.conn,
                column="rental_item_id",
                owner_id=item_id,
                starts=starts,
                ends=ends,
                exclude_id=None,
                label=f"equipment {validation.require_code(equipment_code, 'equipment code')}",
                error_code="equipment_overlap",
            )
        records.ensure_code_available(
            store.conn,
            "guest_access_requests",
            clean_code,
            "accessibility request",
            "duplicate_access_request_code",
        )
        store.insert_register(
            actor,
            "guest_access_request",
            "INSERT INTO guest_access_requests(code, guest_name, kind, starts_at, "
            "ends_at, duration_minutes, rental_item_id, guide_member_id, companions, "
            "needs, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, 'requested', ?, ?, ?)",
            (
                clean_code,
                validation.require_text(guest_name, "guest_name", max_length=160),
                clean_kind,
                timeutil.format_datetime(starts),
                timeutil.format_datetime(ends),
                duration,
                item_id,
                clean_companions,
                validation.optional_text(needs, "needs", max_length=500),
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_request(store.conn, clean_code)


def list_requests(
    conn: records.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    guide_code: str | None = None,
    equipment_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    unassigned_only: bool = False,
    search: str | None = None,
) -> list[dict[str, object]]:
    start, end = snowmaking_common.date_range(from_on, to_on)
    guide_id = members.member_id(conn, guide_code) if guide_code else None
    item_id = (
        records.record_id(school_rentals.get_item(conn, equipment_code)) if equipment_code else None
    )
    rows = records.filtered_rows(
        conn,
        _SELECT,
        _FIELDS,
        (
            ("a.status", validation.optional_choice(status, "status", vocab.ACCESS_STATUSES)),
            ("a.kind", validation.optional_choice(kind, "kind", vocab.ACCESS_KINDS)),
            ("a.guide_member_id", guide_id),
            ("a.rental_item_id", item_id),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("a.code", "a.guest_name"),
        order_by="a.starts_at",
        mapper=lambda row: records.row_dict(row, _FIELDS),
    )
    if start is not None:
        rows = [r for r in rows if str(r["starts_at"])[:10] >= timeutil.format_date(start)]
    if end is not None:
        rows = [r for r in rows if str(r["starts_at"])[:10] <= timeutil.format_date(end)]
    if unassigned_only:
        rows = [
            r
            for r in rows
            if r["guide_code"] is None
            and r["kind"] in vocab.GUIDE_REQUIRED_KINDS
            and r["status"] in vocab.ACCESS_LIVE_STATUSES
        ]
    return rows
