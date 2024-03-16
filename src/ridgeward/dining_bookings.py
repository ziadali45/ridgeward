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

from datetime import timedelta

from ridgeward import dining_common as dc
from ridgeward import dining_status, records, timeutil, validation
from ridgeward.dining_venues import get_venue
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.vocab_dining import (
    DEFAULT_RESERVATION_MINUTES,
    MAX_PARTY_SIZE,
    MAX_RESERVATION_MINUTES,
    MIN_RESERVATION_MINUTES,
    RESERVATION_STATUSES,
    RESERVATION_TRANSITIONS,
)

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
_RESERVATION_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code venue_code guest_name party_size starts_at ends_at "
    "duration_minutes status contact status_reason venue_seats "
    "overlapping_party_size guest_no_shows tabs_opened notes"
)


get_reservation = records.code_getter(
    _RESERVATION_SELECT + "WHERE r.code = ?",
    _RESERVATION_FIELDS,
    "dining reservation",
    "reservation_not_found",
)


def _overlapping_party(
    conn: records.Connection, venue_pk: int, starts_at: str, ends_at: str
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
    duration_minutes: int = DEFAULT_RESERVATION_MINUTES,
    contact: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "reservation code")
    clean_guest = validation.require_text(guest_name, "guest_name", max_length=160)
    party = validation.require_int(party_size, "party_size", minimum=1, maximum=MAX_PARTY_SIZE)
    duration = validation.require_int(
        duration_minutes,
        "duration_minutes",
        minimum=MIN_RESERVATION_MINUTES,
        maximum=MAX_RESERVATION_MINUTES,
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
        dc.create_coded(
            store,
            actor,
            table="dining_reservations",
            entity="dining_reservation",
            label="dining reservation",
            duplicate_code="duplicate_reservation_code",
            code=clean_code,
            columns=(
                "code venue_id guest_name party_size starts_at ends_at duration_minutes "
                "status contact status_reason notes "
            ),
            literals={"status": "booked", "status_reason": ""},
            values=(
                clean_code,
                records.record_id(venue),
                clean_guest,
                party,
                start_text,
                end_text,
                duration,
                validation.optional_text(contact, "contact", max_length=120),
                dc.clean_notes(notes),
            ),
        )
    return get_reservation(store.conn, clean_code)


def list_reservations(
    conn: records.Connection,
    *,
    venue_code: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", RESERVATION_STATUSES)
    venue_pk = records.record_id(get_venue(conn, venue_code)) if venue_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _RESERVATION_SELECT + "WHERE (? IS NULL OR r.venue_id = ?) AND (? IS NULL OR r.status = ?) "
        "AND (? IS NULL OR date(r.starts_at) >= ?) "
        "AND (? IS NULL OR date(r.starts_at) <= ?) "
        "AND (? IS NULL OR r.code LIKE ? ESCAPE '\\' "
        "OR r.guest_name LIKE ? ESCAPE '\\') "
        "ORDER BY r.starts_at, r.code",
        dc.list_params((venue_pk, clean_status), from_on, to_on, pattern, pattern_slots=2),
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
    clean_status, clean_reason = dining_status.required_status_reason(
        status,
        RESERVATION_STATUSES,
        reason,
        required_for=("cancelled",),
        action="cancel a reservation",
    )
    with store.write_transaction():
        reservation = get_reservation(store.conn, code)
        records.require_transition(
            RESERVATION_TRANSITIONS, reservation, clean_status, "dining reservation"
        )
        store.execute_audited(
            actor,
            "status",
            "dining_reservation",
            records.record_id(reservation),
            "UPDATE dining_reservations SET status = ?, status_reason = ?, "
            "updated_at = ? WHERE id = ?",
            (clean_status, clean_reason, timeutil.now_stamp(), reservation["id"]),
            {
                "code": reservation["code"],
                "from": reservation["status"],
                "to": clean_status,
                "reason": clean_reason,
            },
        )
    return get_reservation(store.conn, code)
