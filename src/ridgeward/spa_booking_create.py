"""Spa booking creation: slot checks and the booking insert.

Split from spa_bookings: creation validates the room and
therapist slot before inserting; lookup, listing, and status
moves stay in spa_bookings and spa_booking_status.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, tour_common, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.spa_bookings import get_booking
from ridgeward.spa_common import booking_money, register, require_pool_ready
from ridgeward.spa_package_sessions import require_redeemable, take_session
from ridgeward.spa_rooms import require_open_room, room_capacity
from ridgeward.spa_shifts import require_shift_cover
from ridgeward.spa_therapists import require_bookable_therapist
from ridgeward.spa_treatments import require_active_treatment
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_spa import (
    BOOKING_OCCUPYING_STATUSES,
    CONTRAINDICATIONS,
    MAX_PARTY_SIZE,
    POOL_ROOM_KIND,
    ROOM_KINDS_FOR_TREATMENT,
)


def _check_slot(
    conn: records.Connection,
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
    tour_common.require_no_overlaps(
        conn,
        (
            ("therapist_id", records.record_id(therapist), f"therapist {therapist['code']}"),
            ("room_id", records.record_id(room), f"room {room['code']}"),
        ),
        table="spa_bookings",
        starts_at=starts,
        ends_at=ends,
        occupying=BOOKING_OCCUPYING_STATUSES,
        error_code="spa_overlap",
        buffered=True,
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
    guest = dc.clean_guest(guest_name)
    party = validation.require_int(party_size, "party_size", minimum=1, maximum=MAX_PARTY_SIZE)
    conditions = dc.clean_set(guest_conditions, "guest_conditions", CONTRAINDICATIONS)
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
        _require_no_contraindication(treatment, conditions)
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
            columns=(
                "code treatment_id room_id therapist_id package_id guest_name party_size "
                "guest_conditions starts_at ends_at duration_minutes turnaround_minutes "
                "status unit_price_cents gross_cents discount_kind discount_cents "
                "addons_cents total_cents contact notes "
            ),
            literals={"status": "booked", "addons_cents": 0},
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
                dc.clean_notes(notes),
            ),
        )
        remaining = take_session(store, actor, package) if package else None
    booking = get_booking(store.conn, clean_code)
    booking["discount_pct"] = money["discount_pct"]
    if remaining is not None:
        booking["package_sessions_remaining"] = remaining
    return booking


def _require_no_contraindication(treatment: dict[str, object], conditions: str) -> None:
    """Refuse a guest attesting a condition the treatment bars.

    The attested set is the stored JSON list; only items the
    treatment itself names can clash, in treatment order.
    """
    attested = set(dc.stored_list(conditions))
    barred = treatment["contraindications"]
    clash = [item for item in barred if item in attested] if isinstance(barred, list) else []
    if clash:
        raise ConflictError(
            f"guest attests {', '.join(clash)}, contraindicated for {treatment['code']}",
            code="contraindication_present",
        )
