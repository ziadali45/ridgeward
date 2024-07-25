"""Opening a dining tab at a venue.

Split from ``dining_tabs``, which keeps reading tabs and
the paid-when-covered settlement rule. A tab opens at an
open venue for a stated number of covers, walk-in or
against a reservation, which opening the tab seats.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.dining_bookings import get_reservation
from ridgeward.dining_tabs import get_tab
from ridgeward.dining_venues import get_venue
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.vocab_dining import DEFAULT_TAX_BPS, MAX_COVERS, MAX_TAX_BPS


def open_tab(
    store: Store,
    actor: str,
    *,
    code: str,
    venue_code: str,
    covers: int,
    guest_name: str,
    table_label: str = "",
    reservation_code: str | None = None,
    tax_bps: int = DEFAULT_TAX_BPS,
    opened_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "tab code")
    clean_guest = validation.require_text(guest_name, "guest_name", max_length=160)
    clean_covers = validation.require_int(covers, "covers", minimum=1, maximum=MAX_COVERS)
    clean_tax = validation.require_int(tax_bps, "tax_bps", minimum=0, maximum=MAX_TAX_BPS)
    opened = dc.moment(opened_at, "opened_at")
    with store.write_transaction():
        venue = get_venue(store.conn, venue_code)
        if venue["status"] != "open":
            raise ConflictError(
                f"venue {venue['code']} is {venue['status']} and opens no tabs",
                code="venue_not_open",
            )
        if clean_covers > dc.num(venue, "seats"):
            raise ConflictError(
                f"covers {clean_covers} exceed venue {venue['code']} seats {venue['seats']}",
                code="covers_exceed_seats",
            )
        reservation_pk: int | None = None
        if reservation_code:
            reservation = get_reservation(store.conn, reservation_code)
            if reservation["venue_code"] != venue["code"]:
                raise ConflictError(
                    f"reservation {reservation['code']} is at "
                    f"{reservation['venue_code']}, not {venue['code']}",
                    code="reservation_wrong_venue",
                )
            if reservation["status"] not in ("booked", "seated"):
                raise ConflictError(
                    f"reservation {reservation['code']} is {reservation['status']}",
                    code="reservation_not_live",
                )
            reservation_pk = records.record_id(reservation)
            if reservation["status"] == "booked":
                store.update_stamped(
                    actor,
                    "status",
                    "dining_reservation",
                    reservation_pk,
                    "UPDATE dining_reservations SET status = 'seated', updated_at = ? WHERE id = ?",
                    (),
                    {"code": reservation["code"], "from": "booked", "to": "seated"},
                )
        dc.create_coded(
            store,
            actor,
            table="dining_tabs",
            entity="dining_tab",
            label="dining tab",
            duplicate_code="duplicate_tab_code",
            code=clean_code,
            columns=(
                "code venue_id reservation_id guest_name table_label covers status "
                "tax_bps tip_cents opened_at void_reason notes "
            ),
            literals={"status": "open", "tip_cents": 0, "void_reason": ""},
            values=(
                clean_code,
                records.record_id(venue),
                reservation_pk,
                clean_guest,
                validation.optional_text(table_label, "table_label", max_length=40),
                clean_covers,
                clean_tax,
                timeutil.format_datetime(opened),
                dc.clean_notes(notes),
            ),
        )
    return get_tab(store.conn, clean_code)
