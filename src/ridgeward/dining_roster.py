"""Dining venue roster shifts.

A roster shift links an active member to a venue in a dining
role for a time window. Reservations and their seat accounting
stay in dining_bookings."""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import members, records, snowmaking_common, timeutil, validation
from ridgeward.dining_venues import get_venue
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.vocab_dining import (
    MAX_ROSTER_SHIFT_HOURS,
    ROSTER_ROLES,
)

_ROSTER_SELECT = (
    "SELECT s.*, v.code AS venue_code, m.code AS member_code, "
    "m.name AS member_name FROM dining_roster_shifts s "
    "JOIN dining_venues v ON v.id = s.venue_id "
    "JOIN members m ON m.id = s.member_id "
)

_ROSTER_FIELDS: tuple[str, ...] = records.field_tuple(
    "id venue_code member_code member_name role starts_at ends_at notes"
)


def _roster_dict(row: records.Row) -> dict[str, object]:
    shift = records.row_dict(row, _ROSTER_FIELDS)
    start = timeutil.parse_stored_datetime(str(shift["starts_at"]))
    end = timeutil.parse_stored_datetime(str(shift["ends_at"]))
    shift["minutes"] = int((end - start).total_seconds()) // 60
    return shift


def create_roster_shift(
    store: Store,
    actor: str,
    *,
    venue_code: str,
    member_code: str,
    role: str,
    starts_at: str,
    ends_at: str,
    notes: str = "",
) -> dict[str, object]:
    clean_role = validation.require_choice(role, "role", ROSTER_ROLES)
    start, end, _minutes = snowmaking_common.interval(
        starts_at, ends_at, max_hours=MAX_ROSTER_SHIFT_HOURS
    )
    start_text = timeutil.format_datetime(start)
    end_text = timeutil.format_datetime(end)
    with store.write_transaction():
        venue = get_venue(store.conn, venue_code)
        member = members.active_member(store.conn, member_code, "roster member")
        clash = store.conn.execute(
            _ROSTER_SELECT + "WHERE s.member_id = ? AND s.starts_at < ? AND s.ends_at > ? "
            "ORDER BY s.starts_at LIMIT 1",
            (member["id"], end_text, start_text),
        ).fetchone()
        if clash is not None:
            raise ConflictError(
                f"member {member['code']} already rostered at {clash['venue_code']} "
                f"{clash['starts_at']} to {clash['ends_at']}",
                code="roster_overlap",
            )
        new_id = store.insert_audited(
            actor,
            "create",
            "dining_roster_shift",
            "INSERT INTO dining_roster_shifts(venue_id, member_id, role, starts_at, "
            "ends_at, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(venue),
                member["id"],
                clean_role,
                start_text,
                end_text,
                dc.clean_notes(notes),
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"venue": venue["code"], "member": member["code"], "role": clean_role},
        )
        row = store.conn.execute(_ROSTER_SELECT + "WHERE s.id = ?", (new_id,)).fetchone()
    return _roster_dict(row)


def list_roster_shifts(
    conn: records.Connection,
    *,
    venue_code: str | None = None,
    member_code: str | None = None,
    role: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    clean_role = validation.optional_choice(role, "role", ROSTER_ROLES)
    venue_pk = records.record_id(get_venue(conn, venue_code)) if venue_code else None
    member_pk = members.member_id(conn, member_code) if member_code else None
    rows = conn.execute(
        _ROSTER_SELECT + "WHERE (? IS NULL OR s.venue_id = ?) AND (? IS NULL OR s.member_id = ?) "
        "AND (? IS NULL OR s.role = ?) "
        "AND (? IS NULL OR date(s.starts_at) >= ?) "
        "AND (? IS NULL OR date(s.starts_at) <= ?) "
        "ORDER BY s.starts_at, v.code, m.code",
        dc.list_params((venue_pk, member_pk, clean_role), from_on, to_on),
    ).fetchall()
    return [_roster_dict(row) for row in rows]
