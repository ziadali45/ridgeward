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

from functools import partial

from ridgeward import members, records, school_rentals, snowmaking_common, timeutil, validation
from ridgeward import vocab_guest as vocab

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


def list_requests(
    conn: records.Connection, *, status: str | None = None, kind: str | None = None,
    guide_code: str | None = None, equipment_code: str | None = None, from_on: str | None = None,
    to_on: str | None = None, unassigned_only: bool = False, search: str | None = None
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
