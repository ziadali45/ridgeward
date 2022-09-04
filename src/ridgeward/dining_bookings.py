"""Dining reservations and venue roster shifts.

A reservation holds seats for a time window: the parties whose
windows overlap at one venue share its seat count, so a 40-seat
restaurant may hold four parties of ten at 19:00 but not a fifth,
while a party arriving as another leaves (windows touching, not
overlapping) always fits. Closed venues take no reservations;
seasonal venues book ahead for the season. No-shows are terminal
history that follows the guest name, so the desk can see a repeat
no-show before promising the table again.

Roster shifts link an active member to a venue in a dining role.
A member cannot be rostered twice at once, at the same venue or
across the mountain: overlapping shifts for one person are refused
wherever they are.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import dining_common as dc
from ridgeward import members, records, snowmaking_common, timeutil, validation
from ridgeward import vocab_dining as vocab
from ridgeward.dining_venues import get_venue
from ridgeward.errors import ConflictError
from ridgeward.store import Store

_RESERVATION_SELECT = (
    "SELECT r.*, v.code AS venue_code, v.seats AS venue_seats, "
    "(SELECT COALESCE(SUM(o.party_size), 0) FROM dining_reservations o "
    "WHERE o.venue_id = r.venue_id AND o.status IN ('booked', 'seated') "
    "AND o.starts_at < r.ends_at AND o.ends_at > r.starts_at) "
    "AS overlapping_party_size, "
    "(SELECT COUNT(*) FROM dining_reservations n "
    "WHERE n.guest_name = r.guest_name AND n.status = 'no_show') "
    "AS guest_no_shows, "
    "(SELECT COUNT(*) FROM dining_tabs t WHERE t.reservation_id = r.id) "
    "AS tabs_opened FROM dining_reservations r "
    "JOIN dining_venues v ON v.id = r.venue_id "
)
_RESERVATION_FIELDS_TEXT = (
    "id code venue_code guest_name party_size starts_at ends_at "
    "duration_minutes status contact status_reason venue_seats "
    "overlapping_party_size guest_no_shows tabs_opened notes"
)
_RESERVATION_FIELDS: tuple[str, ...] = tuple(_RESERVATION_FIELDS_TEXT.split())
_ROSTER_SELECT = (
    "SELECT s.*, v.code AS venue_code, m.code AS member_code, "
    "m.name AS member_name FROM dining_roster_shifts s "
    "JOIN dining_venues v ON v.id = s.venue_id "
    "JOIN members m ON m.id = s.member_id "
)
_ROSTER_FIELDS_TEXT = "id venue_code member_code member_name role starts_at ends_at notes"
_ROSTER_FIELDS: tuple[str, ...] = tuple(_ROSTER_FIELDS_TEXT.split())


def get_reservation(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn,
        _RESERVATION_SELECT + "WHERE r.code = ?",
        code,
        "dining reservation",
        "reservation_not_found",
    )
    return records.row_dict(row, _RESERVATION_FIELDS)


def _overlapping_party(
    conn: sqlite3.Connection, venue_pk: int, starts_at: str, ends_at: str
) -> int:
    """Party size already promised seats across one window."""
    row = conn.execute(
        "SELECT COALESCE(SUM(party_size), 0) AS promised FROM dining_reservations "
        "WHERE venue_id = ? AND status IN ('booked', 'seated') "
        "AND starts_at < ? AND ends_at > ?",
        (venue_pk, ends_at, starts_at),
    ).fetchone()
    return int(row["promised"])


def create_reservation(
    store: Store,
    actor: str,
    *,
    code: str,
    venue_code: str,
    guest_name: str,
    party_size: int,
    starts_at: str,
    duration_minutes: int = vocab.DEFAULT_RESERVATION_MINUTES,
    contact: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "reservation code")
    clean_guest = validation.require_text(guest_name, "guest_name", max_length=160)
    party = validation.require_int(
        party_size, "party_size", minimum=1, maximum=vocab.MAX_PARTY_SIZE
    )
    duration = validation.require_int(
        duration_minutes,
        "duration_minutes",
        minimum=vocab.MIN_RESERVATION_MINUTES,
        maximum=vocab.MAX_RESERVATION_MINUTES,
    )
    start = timeutil.parse_datetime(starts_at, "starts_at")
    end = start + timedelta(minutes=duration)
    start_text = timeutil.format_datetime(start)
    end_text = timeutil.format_datetime(end)
    with store.write_transaction():
        venue = get_venue(store.conn, venue_code)
        if venue["status"] == "closed":
            raise ConflictError(
                f"venue {venue['code']} is closed and takes no reservations",
                code="venue_closed",
            )
        seats = dc.num(venue, "seats")
        if party > seats:
            raise ConflictError(
                f"party of {party} exceeds venue {venue['code']} seats {seats}",
                code="party_exceeds_seats",
            )
        promised = _overlapping_party(store.conn, records.record_id(venue), start_text, end_text)
        if promised + party > seats:
            raise ConflictError(
                f"venue {venue['code']} has {seats - promised} seats free across "
                f"{start_text} to {end_text}, party needs {party}",
                code="reservation_capacity_exceeded",
            )
        records.ensure_code_available(
            store.conn,
            "dining_reservations",
            clean_code,
            "dining reservation",
            "duplicate_reservation_code",
        )
        store.insert_register(
            actor,
            "dining_reservation",
            "INSERT INTO dining_reservations(code, venue_id, guest_name, party_size, "
            "starts_at, ends_at, duration_minutes, status, contact, status_reason, "
            "notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'booked', ?, '', ?, ?, ?)",
            (
                clean_code,
                records.record_id(venue),
                clean_guest,
                party,
                start_text,
                end_text,
                duration,
                validation.optional_text(contact, "contact", max_length=120),
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_reservation(store.conn, clean_code)


def list_reservations(
    conn: sqlite3.Connection,
    *,
    venue_code: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.RESERVATION_STATUSES)
    venue_pk = records.record_id(get_venue(conn, venue_code)) if venue_code else None
    start_day, end_day = dc.date_range(from_on, to_on)
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _RESERVATION_SELECT + "WHERE (? IS NULL OR r.venue_id = ?) AND (? IS NULL OR r.status = ?) "
        "AND (? IS NULL OR date(r.starts_at) >= ?) "
        "AND (? IS NULL OR date(r.starts_at) <= ?) "
        "AND (? IS NULL OR r.code LIKE ? ESCAPE '\\' "
        "OR r.guest_name LIKE ? ESCAPE '\\') "
        "ORDER BY r.starts_at, r.code",
        (
            venue_pk,
            venue_pk,
            clean_status,
            clean_status,
            timeutil.format_date(start_day) if start_day else None,
            timeutil.format_date(start_day) if start_day else None,
            timeutil.format_date(end_day) if end_day else None,
            timeutil.format_date(end_day) if end_day else None,
            pattern,
            pattern,
            pattern,
        ),
    ).fetchall()
    return [records.row_dict(row, _RESERVATION_FIELDS) for row in rows]


def set_reservation_status(
    store: Store,
    actor: str,
    code: str,
    status: str,
    *,
    reason: str | None = None,
) -> dict[str, object]:
    """Seat, complete, cancel, or no-show a reservation.

    Cancelling always states why -- the reason is the record the
    desk argues from later -- while a no-show reason is optional
    colour on a guest who simply never arrived.
    """
    clean_status = validation.require_choice(status, "status", vocab.RESERVATION_STATUSES)
    clean_reason = (
        dc.require_reason(reason, "cancel a reservation")
        if clean_status == "cancelled"
        else validation.optional_text(reason, "reason", max_length=300)
    )
    with store.write_transaction():
        reservation = get_reservation(store.conn, code)
        records.require_transition(
            vocab.RESERVATION_TRANSITIONS,
            str(reservation["status"]),
            clean_status,
            "dining reservation",
            str(reservation["code"]),
        )
        store.conn.execute(
            "UPDATE dining_reservations SET status = ?, status_reason = ?, "
            "updated_at = ? WHERE id = ?",
            (clean_status, clean_reason, timeutil.now_stamp(), reservation["id"]),
        )
        store.audit(
            actor,
            "status",
            "dining_reservation",
            records.record_id(reservation),
            {
                "code": reservation["code"],
                "from": reservation["status"],
                "to": clean_status,
                "reason": clean_reason,
            },
        )
    return get_reservation(store.conn, code)


def _roster_dict(row: sqlite3.Row) -> dict[str, object]:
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
    clean_role = validation.require_choice(role, "role", vocab.ROSTER_ROLES)
    start, end, _minutes = snowmaking_common.interval(
        starts_at, ends_at, max_hours=vocab.MAX_ROSTER_SHIFT_HOURS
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
                validation.optional_text(notes, "notes"),
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"venue": venue["code"], "member": member["code"], "role": clean_role},
        )
        row = store.conn.execute(_ROSTER_SELECT + "WHERE s.id = ?", (new_id,)).fetchone()
    return _roster_dict(row)


def list_roster_shifts(
    conn: sqlite3.Connection,
    *,
    venue_code: str | None = None,
    member_code: str | None = None,
    role: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    clean_role = validation.optional_choice(role, "role", vocab.ROSTER_ROLES)
    venue_pk = records.record_id(get_venue(conn, venue_code)) if venue_code else None
    member_pk = members.member_id(conn, member_code) if member_code else None
    start_day, end_day = dc.date_range(from_on, to_on)
    rows = conn.execute(
        _ROSTER_SELECT + "WHERE (? IS NULL OR s.venue_id = ?) AND (? IS NULL OR s.member_id = ?) "
        "AND (? IS NULL OR s.role = ?) "
        "AND (? IS NULL OR date(s.starts_at) >= ?) "
        "AND (? IS NULL OR date(s.starts_at) <= ?) "
        "ORDER BY s.starts_at, v.code, m.code",
        (
            venue_pk,
            venue_pk,
            member_pk,
            member_pk,
            clean_role,
            clean_role,
            timeutil.format_date(start_day) if start_day else None,
            timeutil.format_date(start_day) if start_day else None,
            timeutil.format_date(end_day) if end_day else None,
            timeutil.format_date(end_day) if end_day else None,
        ),
    ).fetchall()
    return [_roster_dict(row) for row in rows]
