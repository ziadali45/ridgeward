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

from ridgeward import dining_common as dc
from ridgeward import records, timeutil
from ridgeward.register_lists import window_listing
from ridgeward.spa_common import buffered_end
from ridgeward.spa_rooms import get_room
from ridgeward.spa_therapists import get_therapist
from ridgeward.spa_treatments import get_treatment
from ridgeward.ticketing_common import num
from ridgeward.vocab_spa import (
    BOOKING_STATUSES,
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


def _booking_dict(row: records.Row) -> dict[str, object]:
    booking = records.row_dict(row, _BOOKING_FIELDS)
    booking["guest_conditions"] = dc.stored_list(row["guest_conditions"])
    booking["package_session_returned"] = bool(booking["package_session_returned"])
    booking["net_cents"] = num(booking, "total_cents") - num(booking, "refund_cents")
    ends = timeutil.parse_stored_datetime(str(booking["ends_at"]))
    booking["free_at"] = timeutil.format_datetime(
        buffered_end(ends, num(booking, "turnaround_minutes"))
    )
    return booking


get_booking = dc.mapped_getter(
    _BOOKING_SELECT + "WHERE b.code = ?", "spa booking", "booking_not_found", _booking_dict
)


list_bookings = window_listing(
    _BOOKING_SELECT,
    (
        ("therapist_code", "b.therapist_id", records.id_filter(get_therapist)),
        (
            "room_code",
            "b.room_id",
            records.id_filter(get_room),
        ),
        ("treatment_code", "b.treatment_id", records.id_filter(get_treatment)),
        ("status", "b.status", BOOKING_STATUSES),
    ),
    date_column="b.starts_at",
    order_by="b.starts_at, b.code",
    search_columns=("b.code", "b.guest_name"),
    mapper=_booking_dict,
)
