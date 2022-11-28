"""Spa bookings: one guest, one treatment, one slot.

Booking snapshots the treatment's duration and price and the
therapist's turnaround buffer, so later catalogue or roster
changes never rewrite a booking already sold. The guest attests
their conditions; any overlap with the treatment's
contraindications refuses the booking outright. Money is exact
cents: gross is price times party size, a member discount takes
10 percent off rounded half up, a redeemed package session
covers the whole gross (one guest only, never combined with the
member rate), and retail add-ons add on top.

Confirmation is earned, never asserted: therapist active and
qualified, on shift for treatment plus buffer, room open (a
pool with an in-range water check that day), and no overlapping
booking for therapist or room inside the buffer -- all
re-checked at confirmation, so changes since booking block it.
Cancellation settles on exact tiers by whole hours of notice
and returns a redeemed package session only at 24 hours or
more; a no-show keeps 75 percent and forfeits the session.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from ridgeward import records, timeutil, validation
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.spa_common import (
    booking_money,
    buffered_end,
    cancellation_terms,
    clean_guest,
    clean_notes,
    clean_set,
    moment,
    move_status,
    no_show_terms,
    num,
    register,
    require_no_overlap,
    require_pool_ready,
    require_reason,
    stored_list,
    window_rows,
)
from ridgeward.spa_packages import require_redeemable, return_session, take_session
from ridgeward.spa_rooms import get_room, require_open_room, room_capacity
from ridgeward.spa_shifts import require_shift_cover
from ridgeward.spa_therapists import require_bookable_therapist
from ridgeward.spa_treatments import require_active_treatment
from ridgeward.store import Store
from ridgeward.vocab_spa import (
    BOOKING_STATUSES,
    BOOKING_TRANSITIONS,
    CONTRAINDICATIONS,
    MAX_PARTY_SIZE,
    PACKAGE_RETURN_HOURS,
    POOL_ROOM_KIND,
    ROOM_KINDS_FOR_TREATMENT,
)

_BOOKING_SELECT = (
    "SELECT b.*, t.code AS treatment_code, t.name AS treatment_name, "
    "t.kind AS treatment_kind, t.qualification AS qualification, "
    "r.code AS room_code, r.kind AS room_kind, r.status AS room_status, "
    "th.code AS therapist_code, pk.code AS package_code, "
    "(SELECT COUNT(*) FROM spa_bookings n WHERE n.guest_name = b.guest_name "
    "AND n.status = 'no_show') AS guest_no_shows, "
    "(SELECT COUNT(*) FROM spa_booking_addons a WHERE a.booking_id = b.id) "
    "AS addons_count "
    "FROM spa_bookings b "
    "JOIN spa_treatments t ON t.id = b.treatment_id "
    "JOIN spa_rooms r ON r.id = b.room_id "
    "JOIN spa_therapists th ON th.id = b.therapist_id "
    "LEFT JOIN spa_packages pk ON pk.id = b.package_id "
)
_BOOKING_FIELDS_TEXT = (
    "id code treatment_code treatment_name treatment_kind qualification "
    "room_code room_kind room_status therapist_code package_code "
    "guest_name party_size starts_at ends_at duration_minutes "
    "turnaround_minutes status status_reason unit_price_cents "
    "gross_cents discount_kind discount_cents addons_cents total_cents "
    "cancellation_fee_cents refund_cents package_session_returned "
    "contact settled_at guest_no_shows addons_count notes"
)
_BOOKING_FIELDS: tuple[str, ...] = tuple(_BOOKING_FIELDS_TEXT.split())


def _booking_dict(row: sqlite3.Row) -> dict[str, object]:
    booking = records.row_dict(row, _BOOKING_FIELDS)
    booking["guest_conditions"] = stored_list(row["guest_conditions"])
    booking["package_session_returned"] = bool(booking["package_session_returned"])
    booking["net_cents"] = num(booking, "total_cents") - num(booking, "refund_cents")
    ends = timeutil.parse_stored_datetime(str(booking["ends_at"]))
    booking["free_at"] = timeutil.format_datetime(
        buffered_end(ends, num(booking, "turnaround_minutes"))
    )
    return booking


get_booking = mapped_getter(
    _BOOKING_SELECT + "WHERE b.code = ?", "spa booking", "booking_not_found", _booking_dict
)


def _check_slot(
    conn: sqlite3.Connection,
    treatment: dict[str, object],
    room: dict[str, object],
    therapist: dict[str, object],
    starts: datetime,
    ends: datetime,
    buffer: int,
    exclude_booking_pk: int | None = None,
) -> None:
    """Room kind, pool readiness, shift cover, and overlap rules."""
    allowed_rooms = ROOM_KINDS_FOR_TREATMENT[str(treatment["kind"])]
    if room["kind"] not in allowed_rooms:
        raise ConflictError(
            f"a {treatment['kind']} treatment needs a "
            f"{'/'.join(allowed_rooms)} room, not {room['kind']} {room['code']}",
            code="room_kind_mismatch",
        )
    if room["kind"] == POOL_ROOM_KIND:
        require_pool_ready(conn, room, timeutil.format_date(starts.date()))
    require_no_overlap(
        conn,
        column="therapist_id",
        owner_pk=records.record_id(therapist),
        owner_label=f"therapist {therapist['code']}",
        starts_at=starts,
        ends_at=ends,
        turnaround_minutes=buffer,
        exclude_booking_pk=exclude_booking_pk,
    )
    require_no_overlap(
        conn,
        column="room_id",
        owner_pk=records.record_id(room),
        owner_label=f"room {room['code']}",
        starts_at=starts,
        ends_at=ends,
        turnaround_minutes=buffer,
        exclude_booking_pk=exclude_booking_pk,
    )
    require_shift_cover(conn, therapist, starts, ends, buffer)


def create_booking(
    store: Store,
    actor: str,
    *,
    code: str,
    treatment_code: str,
    room_code: str,
    therapist_code: str,
    guest_name: str,
    starts_at: str,
    party_size: int = 1,
    guest_conditions: tuple[str, ...] = (),
    member_discount: bool = False,
    package_code: str | None = None,
    notes: str = "",
    contact: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "booking code")
    guest = clean_guest(guest_name)
    party = validation.require_int(party_size, "party_size", minimum=1, maximum=MAX_PARTY_SIZE)
    conditions = clean_set(guest_conditions, "guest_conditions", CONTRAINDICATIONS)
    starts = timeutil.parse_datetime(starts_at, "starts_at")
    if member_discount and package_code:
        raise ValidationError(
            "a package redemption and the member discount cannot combine", code="discount_conflict"
        )
    if package_code and party != 1:
        raise ValidationError(
            "a package session covers one guest; party_size must be 1", code="package_party_size"
        )
    with store.write_transaction():
        treatment = require_active_treatment(store.conn, treatment_code)
        attested = set(stored_list(conditions))
        barred = treatment["contraindications"]
        clash = [item for item in barred if item in attested] if isinstance(barred, list) else []
        if clash:
            raise ConflictError(
                f"guest attests {', '.join(clash)}, contraindicated for {treatment['code']}",
                code="contraindication_present",
            )
        room = require_open_room(store.conn, room_code)
        if party > room_capacity(room):
            raise ConflictError(
                f"room {room['code']} holds {room['capacity']} guest(s), party needs {party}",
                code="capacity_exceeded",
            )
        therapist = require_bookable_therapist(
            store.conn, therapist_code, str(treatment["qualification"])
        )
        duration = num(treatment, "duration_minutes")
        buffer = num(therapist, "turnaround_minutes")
        ends = starts + timedelta(minutes=duration)
        _check_slot(
            store.conn,
            treatment,
            room,
            therapist,
            starts,
            ends,
            buffer,
        )
        package = None
        discount_kind = "none"
        if package_code:
            package = require_redeemable(
                store.conn,
                package_code,
                guest_name=guest,
                treatment_code=str(treatment["code"]),
                on_date=starts.date(),
            )
            discount_kind = "package"
        elif member_discount:
            discount_kind = "member"
        contact_clean = validation.optional_text(contact, "contact", max_length=120)
        unit_price = num(treatment, "price_cents")
        money = booking_money(unit_price, party, discount_kind)
        register(
            store,
            actor,
            "booking",
            clean_code,
            sql=(
                "INSERT INTO spa_bookings(code, treatment_id, room_id, "
                "therapist_id, package_id, guest_name, party_size, "
                "guest_conditions, starts_at, ends_at, duration_minutes, "
                "turnaround_minutes, status, unit_price_cents, gross_cents, "
                "discount_kind, discount_cents, addons_cents, total_cents, "
                "contact, notes, created_at, updated_at) VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(treatment),
                records.record_id(room),
                records.record_id(therapist),
                records.record_id(package) if package else None,
                guest,
                party,
                conditions,
                timeutil.format_datetime(starts),
                timeutil.format_datetime(ends),
                duration,
                buffer,
                unit_price,
                money["gross_cents"],
                discount_kind,
                money["discount_cents"],
                money["total_cents"],
                contact_clean,
                clean_notes(notes),
            ),
        )
        remaining = take_session(store, actor, package) if package else None
    booking = get_booking(store.conn, clean_code)
    booking["discount_pct"] = money["discount_pct"]
    if remaining is not None:
        booking["package_sessions_remaining"] = remaining
    return booking


def list_bookings(
    conn: sqlite3.Connection,
    *,
    therapist_code: str | None = None,
    room_code: str | None = None,
    treatment_code: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    from ridgeward.spa_therapists import get_therapist
    from ridgeward.spa_treatments import get_treatment

    rows = window_rows(
        conn,
        _BOOKING_SELECT,
        equals=(
            (
                "b.therapist_id",
                records.record_id(get_therapist(conn, therapist_code)) if therapist_code else None,
            ),
            ("b.room_id", records.record_id(get_room(conn, room_code)) if room_code else None),
            (
                "b.treatment_id",
                records.record_id(get_treatment(conn, treatment_code)) if treatment_code else None,
            ),
            ("b.status", validation.optional_choice(status, "status", BOOKING_STATUSES)),
        ),
        date_column="b.starts_at",
        from_on=from_on,
        to_on=to_on,
        order_by="b.starts_at, b.code",
        search=search,
        search_columns=("b.code", "b.guest_name"),
    )
    return [_booking_dict(row) for row in rows]


def _confirm(store: Store, booking: dict[str, object]) -> None:
    """The earned-confirmation checks, inside the write transaction."""
    treatment = require_active_treatment(store.conn, str(booking["treatment_code"]))
    room = require_open_room(store.conn, str(booking["room_code"]))
    therapist = require_bookable_therapist(
        store.conn, str(booking["therapist_code"]), str(treatment["qualification"])
    )
    starts = timeutil.parse_stored_datetime(str(booking["starts_at"]))
    ends = timeutil.parse_stored_datetime(str(booking["ends_at"]))
    _check_slot(
        store.conn,
        treatment=treatment,
        room=room,
        therapist=therapist,
        starts=starts,
        ends=ends,
        buffer=num(booking, "turnaround_minutes"),
        exclude_booking_pk=records.record_id(booking),
    )


def _settle(
    store: Store,
    booking: dict[str, object],
    actor: str,
    *,
    status: str,
    terms: dict[str, int],
    reason: str,
    at_text: str,
    return_package_session: bool,
) -> dict[str, object]:
    """Settle a booking cancelled or no-show, audited with money."""
    remaining: int | None = None
    returned = 0
    if return_package_session and booking["package_code"]:
        row = store.conn.execute(
            "SELECT package_id FROM spa_bookings WHERE id = ?", (booking["id"],)
        ).fetchone()
        if row["package_id"] is not None:
            remaining = return_session(store, actor, int(row["package_id"]))
            returned = 1
    store.conn.execute(
        "UPDATE spa_bookings SET status = ?, status_reason = ?, "
        "cancellation_fee_cents = ?, refund_cents = ?, "
        "package_session_returned = ?, settled_at = ?, updated_at = ? "
        "WHERE id = ?",
        (
            status,
            reason,
            terms["cancellation_fee_cents"],
            terms["refund_cents"],
            returned,
            at_text,
            timeutil.now_stamp(),
            records.record_id(booking),
        ),
    )
    store.audit(
        actor,
        "status",
        "spa_booking",
        records.record_id(booking),
        {
            "code": booking["code"],
            "from": booking["status"],
            "to": status,
            "reason": reason,
            "cancellation_fee_cents": terms["cancellation_fee_cents"],
            "refund_cents": terms["refund_cents"],
            "package_session_returned": bool(returned),
        },
    )
    extra: dict[str, object] = dict(terms)
    if remaining is not None:
        extra["package_sessions_remaining"] = remaining
    return extra


def set_booking_status(
    store: Store,
    actor: str,
    code: str,
    status: str,
    *,
    settled_at_text: str | None = None,
    reason: str | None = None,
) -> dict[str, object]:
    """Confirm earned, complete, cancel on tier, or no-show.

    Cancellation always states why and settles on the exact
    notice tier; completing and no-show settle only from
    ``confirmed``, so a merely booked guest is never charged
    the no-show fee.
    """
    clean_status = validation.require_choice(status, "status", BOOKING_STATUSES)
    clean_reason = (
        require_reason(reason, f"move a booking to {clean_status}")
        if clean_status == "cancelled"
        else validation.optional_text(reason, "reason", max_length=300)
    )
    settled_at = moment(settled_at_text, "at")
    extra: dict[str, object] = {}
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        records.require_transition(
            BOOKING_TRANSITIONS,
            str(booking["status"]),
            clean_status,
            "spa booking",
            str(booking["code"]),
        )
        if clean_status in ("confirmed", "completed"):
            if clean_status == "confirmed":
                _confirm(store, booking)
            move_status(store, actor, "booking", booking, clean_status, clean_reason)
            if clean_status == "completed":
                store.conn.execute(
                    "UPDATE spa_bookings SET settled_at = ? WHERE id = ?",
                    (timeutil.format_datetime(settled_at), booking["id"]),
                )
        elif clean_status == "cancelled":
            starts = timeutil.parse_stored_datetime(str(booking["starts_at"]))
            if settled_at >= starts:
                raise ConflictError(
                    f"booking {booking['code']} cannot cancel at or after "
                    f"the {booking['starts_at']} start",
                    code="cancellation_after_start",
                )
            terms = cancellation_terms(num(booking, "total_cents"), starts, settled_at)
            extra = _settle(
                store,
                booking,
                actor,
                status=clean_status,
                terms=terms,
                reason=clean_reason,
                at_text=timeutil.format_datetime(settled_at),
                return_package_session=terms["hours_before"] >= PACKAGE_RETURN_HOURS,
            )
        else:  # no_show
            extra = _settle(
                store,
                booking,
                actor,
                status=clean_status,
                terms=no_show_terms(num(booking, "total_cents")),
                reason=clean_reason,
                at_text=timeutil.format_datetime(settled_at),
                return_package_session=False,
            )
    settled = get_booking(store.conn, code)
    settled.update(extra)
    return settled
